#!/usr/bin/env python3
"""Gap-detector eval harness (docs/11 §11.5).

Indexes a fixture repo with seeded gaps, runs the gap detectors, and reports
precision / recall / F1 — overall and per detector — against the seed manifest. A detected
gap matches a seed when (type, symbol short-name) agree (docs/11 §11.5.1). Writes a JSON
baseline under tests/fixtures/golden/baselines/ for regression tracking (docs/11 §11.6).

Usage:
    python scripts/eval_gaps.py                       # default gapfix fixture
    python scripts/eval_gaps.py --repo <path> --seeds <manifest.json>
    python scripts/eval_gaps.py --no-baseline         # don't write a snapshot

Stdlib + the backend package only. Uses the local hash embedder (no model download).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
DEFAULT_REPO = BACKEND / "tests" / "fixtures" / "repos" / "gapfix"
DEFAULT_SEEDS = BACKEND / "tests" / "fixtures" / "golden" / "seeds" / "gapfix.seeds.json"
BASELINE_DIR = BACKEND / "tests" / "fixtures" / "golden" / "baselines"


def _short(symbol_path: str) -> str:
    return symbol_path.split(".")[-1]


def run_eval(repo_path: Path, seeds_path: Path, tmp_dir: Path) -> dict:
    """Index the fixture, detect gaps, and score against the seed manifest."""
    sys.path.insert(0, str(BACKEND))
    # Force a clean, dependency-free local run into a temp state dir.
    import os

    os.environ.update(
        # capability eval: score every detector, incl. experimental ones (off in prod)
        GAP_EXPERIMENTAL_DETECTORS="1",
        CHROMA_PERSIST_DIR=str(tmp_dir / "chroma"),
        SQLITE_PATH=str(tmp_dir / "ai.db"),
        REPO_CACHE_DIR=str(tmp_dir / "repos"),
        EMBEDDING_PROVIDER="local",
        LLM_PROVIDER="groq",
        GROQ_API_KEY="dummy",
        LOG_LEVEL="error",
    )
    from archintel.config import get_settings
    from archintel.core.engine import ArchIntelEngine

    get_settings.cache_clear()  # type: ignore[attr-defined]
    engine = ArchIntelEngine(get_settings())
    rec = engine.index(str(repo_path))

    # detected gaps + chunk_id → symbol short-name (from the graph store)
    page = engine.gaps(rec.repo_id, limit=1000)
    detected: set[tuple[str, str]] = set()
    detected_by_detector: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for g in page.gaps:
        node = engine.graph.get_node(rec.repo_id, g.primary_chunk_id)
        symbol = _short(node["symbol_path"]) if node else g.primary_chunk_id
        key = (g.type.value, symbol)
        detected.add(key)
        detected_by_detector[g.detector].add(key)

    seeds_raw = json.loads(seeds_path.read_text())["seeds"]
    seed_keys: set[tuple[str, str]] = {(s["type"], s["symbol"]) for s in seeds_raw}

    # Only gap types that have seeds are scorable: the fixture says nothing about whether a
    # finding of an unseeded type is right. Those are listed as `unscored`, not hidden.
    seeded_types = {t for t, _ in seed_keys}
    unscored = sorted(k for k in detected if k[0] not in seeded_types)
    detected = {k for k in detected if k[0] in seeded_types}
    overall = _prf(detected, seed_keys)
    # per-detector: score each detector's detections against the seeds of its types.
    per_detector: dict[str, dict] = {}
    for det, dets in sorted(detected_by_detector.items()):
        dets = {k for k in dets if k[0] in seeded_types}
        if not dets:
            continue
        types = {t for t, _ in dets}
        relevant_seeds = {k for k in seed_keys if k[0] in types}
        per_detector[det] = _prf(dets, relevant_seeds)

    return {
        "repo": repo_path.name,
        "indexed_chunks": rec.chunk_count,
        "detected": len(detected),
        "seeded": len(seed_keys),
        "overall": overall,
        "per_detector": per_detector,
        "missed": sorted(seed_keys - detected),
        "false_positives": sorted(detected - seed_keys),
        "unscored": unscored,
    }


def _prf(detected: set, expected: set) -> dict:
    """Precision / recall / F1 for a detected vs expected key set."""
    tp = len(detected & expected)
    fp = len(detected - expected)
    fn = len(expected - detected)
    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {"precision": round(precision, 3), "recall": round(recall, 3),
            "f1": round(f1, 3), "tp": tp, "fp": fp, "fn": fn}


def print_report(result: dict) -> None:
    o = result["overall"]
    print(f"\nGAP EVAL — repo={result['repo']}  chunks={result['indexed_chunks']}  "
          f"seeded={result['seeded']}  detected={result['detected']}")
    print(f"{'detector':32} {'P':>6} {'R':>6} {'F1':>6}  (tp/fp/fn)")
    print("-" * 64)
    for det, m in result["per_detector"].items():
        print(f"{det:32} {m['precision']:6.2f} {m['recall']:6.2f} {m['f1']:6.2f}  "
              f"({m['tp']}/{m['fp']}/{m['fn']})")
    print("-" * 64)
    print(f"{'OVERALL':32} {o['precision']:6.2f} {o['recall']:6.2f} {o['f1']:6.2f}  "
          f"({o['tp']}/{o['fp']}/{o['fn']})")
    if result["missed"]:
        print("missed seeds:", result["missed"])
    if result["false_positives"]:
        print("false positives:", result["false_positives"])
    if result.get("unscored"):
        print("unscored (no seeds of this type):", result["unscored"])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Gap-detector eval (docs/11 §11.5).")
    p.add_argument("--repo", default=str(DEFAULT_REPO))
    p.add_argument("--seeds", default=str(DEFAULT_SEEDS))
    p.add_argument("--no-baseline", action="store_true", help="Don't write a baseline snapshot.")
    args = p.parse_args(argv)

    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        result = run_eval(Path(args.repo), Path(args.seeds), Path(tmp))
    print_report(result)

    if not args.no_baseline:
        BASELINE_DIR.mkdir(parents=True, exist_ok=True)
        out = BASELINE_DIR / f"gaps_{int(time.time())}.json"
        out.write_text(json.dumps(result, indent=2) + "\n")
        print(f"\nwrote baseline {out.relative_to(REPO_ROOT)}")

    # Non-zero exit if overall recall is poor — usable as a CI gate (docs/11 §11.6.2).
    return 0 if result["overall"]["recall"] >= 0.8 else 1


if __name__ == "__main__":
    raise SystemExit(main())
