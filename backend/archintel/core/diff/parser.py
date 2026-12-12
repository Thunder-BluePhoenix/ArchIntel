"""Unified-diff parser (docs/16 §16.2). Pure + testable — no git, no I/O.

Extracts, per changed file, the new-side line numbers that were added/changed and the
old-side line numbers that were removed, so the overlay can map hunks to chunks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_DIFF_GIT_RE = re.compile(r"^diff --git a/(.+) b/(.+)$")


@dataclass
class FileDiff:
    path: str
    old_path: str | None = None
    is_new: bool = False
    is_deleted: bool = False
    added_lines: set[int] = field(default_factory=set)    # new-side line numbers
    removed_lines: set[int] = field(default_factory=set)   # old-side line numbers
    # Where each run of added lines lands in the OLD file: (old line it follows, whether the
    # run's first non-blank line is indented). A pure insertion removes nothing, so without
    # this the base symbol it lands inside would never be seen as changed. Judging a run by
    # its first line keeps a new top-level `def` (indented body) from blaming its neighbour.
    insertions: list[tuple[int, bool]] = field(default_factory=list)

    @property
    def additions(self) -> int:
        return len(self.added_lines)

    @property
    def deletions(self) -> int:
        return len(self.removed_lines)

    @property
    def changed_new_lines(self) -> set[int]:
        return set(self.added_lines)


def parse_unified_diff(text: str) -> list[FileDiff]:
    """Parse `git diff` / unified-diff text into per-file changed-line sets."""
    files: list[FileDiff] = []
    cur: FileDiff | None = None
    old_ln = new_ln = 0
    run_at, run_decided = -1, False  # current run of '+' lines (see FileDiff.insertions)

    for raw in text.splitlines():
        m = _DIFF_GIT_RE.match(raw)
        if m:
            cur = FileDiff(path=_strip_prefix(m.group(2)), old_path=_strip_prefix(m.group(1)))
            files.append(cur)
            continue
        if cur is None:
            continue
        if raw.startswith("--- "):
            if raw[4:].strip() == "/dev/null":
                cur.is_new = True
            continue
        if raw.startswith("+++ "):
            if raw[4:].strip() == "/dev/null":
                cur.is_deleted = True
            continue
        hm = _HUNK_RE.match(raw)
        if hm:
            old_ln = int(hm.group(1))
            new_ln = int(hm.group(3))
            if hm.group(2) == "0":  # `-N,0`: nothing removed, insertion goes *after* line N
                old_ln += 1
            continue
        if not raw:
            continue
        tag = raw[0]
        if tag != "+":
            run_at = -1
        if tag == "+":
            cur.added_lines.add(new_ln)
            body = raw[1:]
            if run_at != old_ln - 1:          # a new run of insertions starts here
                run_at, run_decided = old_ln - 1, False
            if not run_decided and body.strip():
                cur.insertions.append((run_at, body[:1] in (" ", "\t")))
                run_decided = True
            new_ln += 1
        elif tag == "-":
            cur.removed_lines.add(old_ln)
            old_ln += 1
        elif tag == " ":
            old_ln += 1
            new_ln += 1
        # '\' (no newline at EOF) and any other meta lines are ignored
    return files


def _strip_prefix(p: str) -> str:
    for pre in ("a/", "b/"):
        if p.startswith(pre):
            return p[2:]
    return p
