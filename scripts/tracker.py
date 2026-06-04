#!/usr/bin/env python3
"""Auto-generate the live-metrics section of docs/10-phase-tracker.md from real project state.

This script reads *actual* project state — pytest results, the filesystem, ChromaDB,
the SQLite repo registry, and git — and rewrites ONLY the auto-generated block of the
phase tracker (delimited by AUTO-GENERATED markers) plus two header fields ("Last
updated" and "Overall progress"). Everything else — BLOCKERS/NOTES, the Decision Log,
the Known Risks Log, and manually-checked checkboxes — is preserved byte-for-byte.

Design contract (see docs/24-contributing.md §8 and docs/10-phase-tracker.md):
  * Manual content is never overwritten. Auto fields live between the markers
        <!-- AUTO-GENERATED: do not edit below this line -->
        <!-- END AUTO-GENERATED -->
  * Missing inputs degrade gracefully: no pytest report -> skip test counts; ChromaDB
    not running -> skip chunk counts; no SQLite registry -> skip repo counts. Never fail.
  * --dry-run prints the generated block and a diff without writing.
  * A unified diff of what changed is always printed before writing.
  * Dependencies: Python stdlib only, plus `chromadb` (already a backend dependency),
    imported lazily and optionally. No new dependencies.

Usage:
    python scripts/tracker.py            # update the tracker in place
    python scripts/tracker.py --dry-run  # preview generated block + diff, do not write
    make tracker                         # same as the plain invocation

Exit codes: 0 on success (including no-op), 1 on unexpected error.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import difflib
import json
import os
import re
import sqlite3
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --------------------------------------------------------------------------- #
# Constants
# --------------------------------------------------------------------------- #

TRACKER_REL_PATH = "docs/10-phase-tracker.md"
PYTEST_REPORT_REL_PATH = ".report.json"  # produced by `pytest --json-report`

AUTO_START = "<!-- AUTO-GENERATED: do not edit below this line -->"
AUTO_END = "<!-- END AUTO-GENERATED -->"

# Anchor after which the auto block is inserted if the markers don't yet exist.
# This is the last line of the status-summary section in the tracker header.
INSERT_ANCHOR_RE = re.compile(r"^\*\*Legend:\*\*.*$", re.MULTILINE)

PROGRESS_BLOCKS = 10  # width of the text progress bar

# Ordered list of phases as they appear in the tracker. Used so the per-phase
# table is rendered in a stable order even if parsing yields them differently.
PHASE_ORDER: tuple[str, ...] = (
    "0", "1", "2", "2.5", "3", "3.5", "4", "5", "6", "7", "8", "9", "10",
)

# Heuristic mapping of phase -> source-path globs (relative to repo root). Each
# existing file is attributed to the FIRST phase whose globs match it, so a file
# is never double-counted. This mapping is intentionally editable: update it when
# the folder structure (docs/03) gains new files. Globs use Path.glob semantics.
PHASE_FILE_GLOBS: dict[str, list[str]] = {
    "0": [
        "backend/archintel/main.py",
        "backend/archintel/config.py",
        "backend/archintel/deps.py",
        "backend/archintel/api/errors.py",
        "backend/archintel/api/routes_index.py",
        "backend/archintel/api/routes_status.py",
        "backend/archintel/api/routes_chat.py",
        "backend/archintel/core/engine.py",
        "backend/archintel/core/store/chroma.py",
        "backend/archintel/core/store/registry.py",
        "backend/archintel/core/providers/base.py",
        "backend/archintel/core/providers/claude.py",
        "backend/archintel/core/providers/factory.py",
        "backend/archintel/core/providers/embeddings.py",
        "backend/archintel/core/ingestion/cloner.py",
        "backend/archintel/core/ingestion/discovery.py",
        "backend/archintel/core/ingestion/pipeline.py",
        "backend/archintel/jobs/*.py",
    ],
    "1": [
        "backend/archintel/core/chunking/*.py",
        "backend/archintel/core/ingestion/commits.py",
    ],
    "2": [
        "backend/archintel/core/reasoning/prompts.py",
        "backend/archintel/core/reasoning/chat.py",
        "backend/archintel/core/retrieval/retriever.py",
        "backend/archintel/core/retrieval/context.py",
        "web/src/app/**/*.tsx",
        "web/src/components/chat/**/*.tsx",
        "web/src/lib/*.ts",
    ],
    "2.5": [
        "backend/archintel/core/store/*cost*.py",
        "backend/archintel/api/*cost*.py",
        "config/pricing.yaml",
    ],
    "3": [
        "backend/archintel/core/graph/*.py",
        "backend/archintel/core/gaps/*.py",
        "backend/archintel/core/retrieval/expander.py",
        "backend/archintel/core/retrieval/ranker.py",
        "backend/archintel/core/reasoning/intent.py",
        "backend/archintel/api/routes_gaps.py",
    ],
    "3.5": [
        "backend/archintel/core/*health*.py",
        "backend/archintel/api/*health*.py",
        "web/src/components/**/*ealth*.tsx",
    ],
    "4": [
        "backend/archintel/api/routes_graph.py",
        "web/src/components/graph/**/*.tsx",
        "web/src/app/repo/**/graph/*.tsx",
    ],
    "5": [
        "extension/src/**/*.ts",
        "extension/src/**/*.tsx",
        "extension/manifest.json",
    ],
    "6": [
        "cli/archintel_cli/**/*.py",
    ],
    "7": [
        "backend/archintel/core/providers/gemini.py",
        "backend/archintel/core/providers/ollama.py",
        "backend/archintel/core/providers/fallback.py",
    ],
    "8": [
        "backend/archintel/core/synapseos/**/*.py",
    ],
    "9": [
        "backend/archintel/api/*diff*.py",
        "backend/archintel/api/*webhook*.py",
        "backend/archintel/core/**/*diff*.py",
    ],
    "10": [
        "backend/archintel/core/groups/**/*.py",
        "backend/archintel/api/*group*.py",
        "backend/archintel/core/**/*graph_query*.py",
    ],
}

# Heuristic mapping of a pytest nodeid substring -> phase, checked in order. The
# first matching keyword wins; anything unmatched falls back to FALLBACK_TEST_PHASE.
TEST_KEYWORD_PHASE: tuple[tuple[str, str], ...] = (
    ("synapseos", "8"),
    ("groups", "10"),
    ("graph_query", "10"),
    ("webhook", "9"),
    ("diff", "9"),
    ("gemini", "7"),
    ("ollama", "7"),
    ("fallback", "7"),
    ("cli", "6"),
    ("extension", "5"),
    ("graph", "3"),
    ("gaps", "3"),
    ("intent", "3"),
    ("health", "3.5"),
    ("cost", "2.5"),
    ("chunking", "1"),
    ("chunk", "1"),
    ("commits", "1"),
    ("reasoning", "2"),
    ("retriev", "2"),
    ("chat", "2"),
)
FALLBACK_TEST_PHASE = "0"


# --------------------------------------------------------------------------- #
# Data containers
# --------------------------------------------------------------------------- #


@dataclass
class PhaseChecklist:
    """Checkbox state parsed for a single phase from the tracker markdown."""

    phase: str
    name: str = ""
    checked: int = 0
    total: int = 0

    @property
    def percent(self) -> int:
        """Completion percentage of this phase's checklist (0 when no tasks)."""
        return round(100 * self.checked / self.total) if self.total else 0


@dataclass
class TestCounts:
    """Aggregate and per-phase pytest results."""

    available: bool = False
    total: int = 0
    passed: int = 0
    per_phase: dict[str, tuple[int, int]] = field(default_factory=dict)  # phase -> (passed, total)


@dataclass
class ProjectState:
    """All real-world state gathered for rendering the tracker."""

    checklists: dict[str, PhaseChecklist]
    files_per_phase: dict[str, int]
    tests: TestCounts
    indexed_repos: int | None  # None => registry unavailable
    repo_states: dict[str, int]
    total_chunks: int | None  # None => ChromaDB unavailable
    collection_count: int | None
    git_branch: str | None
    git_last_commit: str | None
    generated_at: str


# --------------------------------------------------------------------------- #
# Discovery helpers
# --------------------------------------------------------------------------- #


def find_repo_root() -> Path:
    """Return the repository root (the parent of this script's ``scripts/`` dir)."""
    return Path(__file__).resolve().parents[1]


def load_pytest_report(root: Path) -> TestCounts:
    """Parse pytest's JSON report (``.report.json``) into aggregate + per-phase counts.

    Produced by ``pytest --json-report``. If the file is absent or unparseable, returns
    a TestCounts with ``available=False`` (the caller renders "n/a"); never raises.
    """
    report_path = root / PYTEST_REPORT_REL_PATH
    if not report_path.is_file():
        return TestCounts(available=False)
    try:
        data = json.loads(report_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return TestCounts(available=False)

    summary = data.get("summary", {})
    total = int(summary.get("total", 0))
    passed = int(summary.get("passed", 0))

    per_phase: dict[str, list[int]] = {}  # phase -> [passed, total]
    for test in data.get("tests", []):
        nodeid = str(test.get("nodeid", ""))
        outcome = str(test.get("outcome", ""))
        phase = _phase_for_nodeid(nodeid)
        slot = per_phase.setdefault(phase, [0, 0])
        slot[1] += 1
        if outcome == "passed":
            slot[0] += 1

    return TestCounts(
        available=True,
        total=total,
        passed=passed,
        per_phase={p: (v[0], v[1]) for p, v in per_phase.items()},
    )


def _phase_for_nodeid(nodeid: str) -> str:
    """Map a pytest nodeid to a phase via the first matching keyword."""
    low = nodeid.lower()
    for keyword, phase in TEST_KEYWORD_PHASE:
        if keyword in low:
            return phase
    return FALLBACK_TEST_PHASE


def count_files_per_phase(root: Path) -> dict[str, int]:
    """Count existing source files attributed to each phase via PHASE_FILE_GLOBS.

    Each existing file is attributed to the first phase (in PHASE_ORDER) whose globs
    match it, so files are never double-counted. Missing paths simply contribute 0.
    """
    counts: dict[str, int] = {p: 0 for p in PHASE_ORDER}
    seen: set[Path] = set()
    for phase in PHASE_ORDER:
        for pattern in PHASE_FILE_GLOBS.get(phase, []):
            for match in root.glob(pattern):
                if not match.is_file():
                    continue
                resolved = match.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                counts[phase] += 1
    return counts


def query_chromadb(root: Path) -> tuple[int | None, int | None]:
    """Return (total_chunk_count, collection_count) from ChromaDB, or (None, None).

    Tries an embedded persistent client at ``CHROMA_PERSIST_DIR`` (default
    ``./.archintel/chroma``). If ``chromadb`` isn't importable, the directory is
    absent, or any error occurs, returns (None, None) so the caller renders "n/a".
    """
    persist_dir = os.environ.get("CHROMA_PERSIST_DIR", str(root / ".archintel" / "chroma"))
    if not Path(persist_dir).is_dir():
        return None, None
    try:
        import chromadb  # type: ignore  # optional, lazy import
    except ImportError:
        return None, None
    try:
        client = chromadb.PersistentClient(path=persist_dir)
        collections = client.list_collections()
        total = 0
        for col in collections:
            try:
                total += int(col.count())
            except Exception:  # noqa: BLE001 - one bad collection shouldn't abort
                continue
        return total, len(collections)
    except Exception:  # noqa: BLE001 - ChromaDB unavailable / version mismatch
        return None, None


def query_registry(root: Path) -> tuple[int | None, dict[str, int]]:
    """Return (indexed_repo_count, {state: count}) from the SQLite registry, or (None, {}).

    Reads the ``repos`` table from ``SQLITE_PATH`` (default ``./.archintel/archintel.db``).
    Returns (None, {}) if the DB or table is absent or unreadable; never raises.
    """
    db_path = os.environ.get("SQLITE_PATH", str(root / ".archintel" / "archintel.db"))
    if not Path(db_path).is_file():
        return None, {}
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    except sqlite3.Error:
        return None, {}
    try:
        cur = conn.execute("SELECT state, COUNT(*) FROM repos GROUP BY state")
        states: dict[str, int] = {str(row[0]): int(row[1]) for row in cur.fetchall()}
        total = sum(states.values())
        return total, states
    except sqlite3.Error:
        # Table missing or schema differs.
        return None, {}
    finally:
        conn.close()


def git_info(root: Path) -> tuple[str | None, str | None]:
    """Return (current_branch, "last_short_sha (date)") via git, or (None, None) on failure."""

    def _run(args: list[str]) -> str | None:
        try:
            out = subprocess.run(
                ["git", *args],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=10,
                check=True,
            )
            return out.stdout.strip()
        except (subprocess.SubprocessError, OSError):
            return None

    branch = _run(["rev-parse", "--abbrev-ref", "HEAD"])
    last = _run(["log", "-1", "--format=%h (%cd)", "--date=short"])
    return branch, last


# --------------------------------------------------------------------------- #
# Markdown parsing
# --------------------------------------------------------------------------- #

_PHASE_HEADING_RE = re.compile(r"^###\s+Phase\s+([\d.]+)\b[^\n]*", re.MULTILINE)
_CHECKED_RE = re.compile(r"^\s*-\s*\[[xX]\]")
_UNCHECKED_RE = re.compile(r"^\s*-\s*\[\s\]")


def parse_phase_checkboxes(text: str) -> dict[str, PhaseChecklist]:
    """Parse per-phase checkbox completion from the tracker markdown.

    A phase section starts at a ``### Phase N — ...`` heading and runs until the next
    ``###``/``##`` heading. Counts ``- [x]`` (checked) and ``- [ ]`` (unchecked) lines.
    This is READ-ONLY: it never modifies the checkboxes, only tallies them.
    """
    checklists: dict[str, PhaseChecklist] = {}
    headings = list(_PHASE_HEADING_RE.finditer(text))
    for idx, match in enumerate(headings):
        phase = match.group(1)
        name = match.group(0).lstrip("# ").strip()
        start = match.end()
        end = headings[idx + 1].start() if idx + 1 < len(headings) else len(text)
        # Stop early if a top-level (## ) section begins before the next phase heading.
        section = text[start:end]
        next_section = re.search(r"^##\s", section, re.MULTILINE)
        if next_section:
            section = section[: next_section.start()]
        checked = total = 0
        for line in section.splitlines():
            if _CHECKED_RE.match(line):
                checked += 1
                total += 1
            elif _UNCHECKED_RE.match(line):
                total += 1
        checklists[phase] = PhaseChecklist(phase=phase, name=name, checked=checked, total=total)
    return checklists


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def progress_bar(percent: int) -> str:
    """Render a fixed-width text progress bar for a 0-100 percentage."""
    pct = max(0, min(100, percent))
    filled = round(pct / 100 * PROGRESS_BLOCKS)
    filled = max(0, min(PROGRESS_BLOCKS, filled))
    return "`" + "█" * filled + "░" * (PROGRESS_BLOCKS - filled) + "`"


def overall_percent(checklists: dict[str, PhaseChecklist]) -> tuple[int, int, int]:
    """Return (percent, checked, total) aggregated across all phases' checkboxes."""
    checked = sum(c.checked for c in checklists.values())
    total = sum(c.total for c in checklists.values())
    pct = round(100 * checked / total) if total else 0
    return pct, checked, total


def gather_state(root: Path, text: str) -> ProjectState:
    """Collect all real-world state needed to render the auto block."""
    checklists = parse_phase_checkboxes(text)
    files_per_phase = count_files_per_phase(root)
    tests = load_pytest_report(root)
    indexed_repos, repo_states = query_registry(root)
    total_chunks, collection_count = query_chromadb(root)
    branch, last_commit = git_info(root)
    generated_at = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return ProjectState(
        checklists=checklists,
        files_per_phase=files_per_phase,
        tests=tests,
        indexed_repos=indexed_repos,
        repo_states=repo_states,
        total_chunks=total_chunks,
        collection_count=collection_count,
        git_branch=branch,
        git_last_commit=last_commit,
        generated_at=generated_at,
    )


def render_auto_block(state: ProjectState) -> str:
    """Render the full auto-generated block, including its delimiting markers."""
    pct, checked, total = overall_percent(state.checklists)

    # Summary table.
    tests_cell = (
        f"{state.tests.passed} passing / {state.tests.total} total"
        if state.tests.available
        else "n/a (run `make test` with --json-report)"
    )
    repos_cell = (
        f"{state.indexed_repos} "
        + (
            "(" + ", ".join(f"{k}:{v}" for k, v in sorted(state.repo_states.items())) + ")"
            if state.repo_states
            else ""
        )
        if state.indexed_repos is not None
        else "n/a (registry not found)"
    )
    chunks_cell = (
        f"{state.total_chunks:,} across {state.collection_count} collection(s)"
        if state.total_chunks is not None
        else "n/a (ChromaDB not running)"
    )
    git_cell = state.git_branch or "n/a"
    commit_cell = state.git_last_commit or "n/a"

    lines: list[str] = []
    lines.append(AUTO_START)
    lines.append(
        f"<!-- Generated by scripts/tracker.py at {state.generated_at}. "
        "Manual edits in this block will be overwritten. Run `make tracker` to refresh. -->"
    )
    lines.append("")
    lines.append("### Live metrics (auto-generated)")
    lines.append("")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(f"| Last refreshed | {state.generated_at} |")
    lines.append(f"| Git branch | `{git_cell}` |")
    lines.append(f"| Last commit | {commit_cell} |")
    lines.append(f"| Overall progress | {progress_bar(pct)} {pct}% ({checked}/{total} tasks) |")
    lines.append(f"| Tests | {tests_cell} |")
    lines.append(f"| Indexed repos | {repos_cell} |")
    lines.append(f"| Chunks indexed | {chunks_cell} |")
    lines.append("")
    lines.append("| Phase | Progress | Tasks | Files | Tests (pass/total) |")
    lines.append("|---|---|---|---|---|")
    for phase in PHASE_ORDER:
        cl = state.checklists.get(phase)
        if cl is None:
            continue
        files = state.files_per_phase.get(phase, 0)
        if state.tests.available and phase in state.tests.per_phase:
            tp, tt = state.tests.per_phase[phase]
            tests_col = f"{tp}/{tt}"
        else:
            tests_col = "n/a" if not state.tests.available else "0/0"
        lines.append(
            f"| {phase} | {progress_bar(cl.percent)} {cl.percent}% "
            f"| {cl.checked}/{cl.total} | {files} | {tests_col} |"
        )
    lines.append("")
    lines.append(AUTO_END)
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# File rewriting
# --------------------------------------------------------------------------- #


def apply_updates(text: str, state: ProjectState) -> str:
    """Return the tracker text with the auto block and header fields updated.

    Replaces the region between AUTO_START and AUTO_END (inclusive) with a freshly
    rendered block; if the markers are absent, inserts the block after the status-
    summary legend line. Also updates the manual header's "Last updated" and
    "Overall progress" rows in place. All other content is preserved verbatim.
    """
    block = render_auto_block(state)

    # 1. Replace or insert the auto-generated block.
    if AUTO_START in text and AUTO_END in text:
        pattern = re.compile(
            re.escape(AUTO_START) + r".*?" + re.escape(AUTO_END),
            re.DOTALL,
        )
        text = pattern.sub(lambda _m: block, text, count=1)
    else:
        anchor = INSERT_ANCHOR_RE.search(text)
        insertion = "\n\n" + block
        if anchor:
            pos = anchor.end()
            text = text[:pos] + insertion + text[pos:]
        else:
            text = text.rstrip("\n") + "\n" + insertion + "\n"

    # 2. Update the manual header "Last updated" row (single-line, precise).
    text = re.sub(
        r"^\|\s*\*\*Last updated\*\*\s*\|.*\|\s*$",
        f"| **Last updated** | {state.generated_at} (via `scripts/tracker.py`) |",
        text,
        count=1,
        flags=re.MULTILINE,
    )

    # 3. Update the manual header "Overall progress" row.
    pct, checked, total = overall_percent(state.checklists)
    text = re.sub(
        r"^\|\s*\*\*Overall progress\*\*\s*\|.*\|\s*$",
        f"| **Overall progress** | {progress_bar(pct)} {pct}% |",
        text,
        count=1,
        flags=re.MULTILINE,
    )

    return text


def print_diff(old: str, new: str, path: Path) -> bool:
    """Print a unified diff of old vs new content. Returns True if there were changes."""
    old_lines = old.splitlines(keepends=True)
    new_lines = new.splitlines(keepends=True)
    diff = list(
        difflib.unified_diff(
            old_lines,
            new_lines,
            fromfile=f"{path} (current)",
            tofile=f"{path} (generated)",
        )
    )
    if not diff:
        print(f"No changes to {path}.")
        return False
    sys.stdout.writelines(diff)
    if not diff[-1].endswith("\n"):
        print()
    return True


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #


def main(argv: list[str] | None = None) -> int:
    """CLI entry point. Returns a process exit code."""
    parser = argparse.ArgumentParser(
        description="Refresh the auto-generated metrics in docs/10-phase-tracker.md."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the generated block and diff without writing to disk.",
    )
    parser.add_argument(
        "--tracker",
        default=None,
        help=f"Path to the tracker file (default: <repo>/{TRACKER_REL_PATH}).",
    )
    args = parser.parse_args(argv)

    root = find_repo_root()
    tracker_path = Path(args.tracker) if args.tracker else root / TRACKER_REL_PATH

    if not tracker_path.is_file():
        print(f"ERROR: tracker file not found at {tracker_path}", file=sys.stderr)
        return 1

    try:
        original = tracker_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"ERROR: could not read {tracker_path}: {exc}", file=sys.stderr)
        return 1

    state = gather_state(root, original)
    updated = apply_updates(original, state)

    if args.dry_run:
        print("=== Generated auto block (dry run) ===\n")
        print(render_auto_block(state))
        print("\n=== Diff (not written) ===\n")
        print_diff(original, updated, tracker_path)
        return 0

    changed = print_diff(original, updated, tracker_path)
    if not changed:
        return 0

    try:
        tracker_path.write_text(updated, encoding="utf-8")
    except OSError as exc:
        print(f"ERROR: could not write {tracker_path}: {exc}", file=sys.stderr)
        return 1
    print(f"\nUpdated {tracker_path}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
