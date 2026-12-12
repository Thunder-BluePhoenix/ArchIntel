#!/usr/bin/env python3
"""Real-repo gap precision benchmark.

The seeded-fixture eval (eval_gaps.py) proves the detectors fire on planted gaps. This one
answers "are the findings true on real code?": index a public repo, sample up to K gaps per
type, hand-label each row (y = real gap, n = false positive, ? = unsure), then score.

Usage:
    python scripts/bench_real.py sample https://github.com/pallets/flask --per-type 8
        -> bench/flask.labels.csv   (fill the `label` + `note` columns)
    python scripts/bench_real.py score bench/flask.labels.csv [more.csv ...]

Recall is not measured: real repos have no ground truth for "every gap that exists".
Precision only, with a Wilson 95% interval so small samples don't overclaim.
"""

from __future__ import annotations

import argparse
import csv
import math
import os
import random
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
OUT_DIR = REPO_ROOT / "bench"
FIELDS = ["gap_id", "type", "severity", "score", "file", "lines", "symbol", "title",
          "detail", "label", "note"]


def sample(repo_url: str, per_type: int, seed: int, state_dir: Path) -> Path:
    sys.path.insert(0, str(BACKEND))
    os.environ.update(
        CHROMA_PERSIST_DIR=str(state_dir / "chroma"),
        SQLITE_PATH=str(state_dir / "ai.db"),
        REPO_CACHE_DIR=str(state_dir / "repos"),
        EMBEDDING_PROVIDER="local",
        LLM_PROVIDER=os.environ.get("LLM_PROVIDER", "groq"),
        GROQ_API_KEY=os.environ.get("GROQ_API_KEY", "dummy"),
        LOG_LEVEL="error",
    )
    from archintel.config import get_settings
    from archintel.core.engine import ArchIntelEngine

    get_settings.cache_clear()  # type: ignore[attr-defined]
    engine = ArchIntelEngine(get_settings())
    rec = engine.index(repo_url)

    gaps, offset = [], 0
    while True:  # page through everything
        page = engine.gaps(rec.repo_id, limit=500, offset=offset)
        gaps.extend(page.gaps)
        if len(page.gaps) < 500:
            break
        offset += 500

    by_type: dict[str, list] = defaultdict(list)
    for g in gaps:
        by_type[g.type.value].append(g)

    rng = random.Random(seed)  # fixed seed -> reproducible sample
    rows = []
    print(f"{rec.chunk_count} chunks, {len(gaps)} gaps")
    for t, items in sorted(by_type.items()):
        picked = rng.sample(items, min(per_type, len(items)))
        print(f"  {t:28} total={len(items):5}  sampled={len(picked)}")
        for g in picked:
            ev = g.evidence[0] if g.evidence else None
            node = engine.graph.get_node(rec.repo_id, g.primary_chunk_id)
            rows.append({
                "gap_id": g.gap_id, "type": t, "severity": g.severity.value,
                "score": round(g.score, 3),
                "file": ev.file if ev else "",
                "lines": f"{ev.start_line}-{ev.end_line}" if ev else "",
                "symbol": node["symbol_path"] if node else "",
                "title": g.title, "detail": g.detail, "label": "", "note": "",
            })

    OUT_DIR.mkdir(exist_ok=True)
    name = repo_url.rstrip("/").split("/")[-1].removesuffix(".git")
    out = OUT_DIR / f"{name}.labels.csv"
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    # keep totals so the report can say "N findings of this type exist"
    with (OUT_DIR / f"{name}.totals.csv").open("w", newline="") as f:
        totals = [[t, len(v)] for t, v in sorted(by_type.items())]
        csv.writer(f).writerows([["type", "total"], *totals])
    print(f"wrote {out}  ({len(rows)} rows to label; local clone under {state_dir / 'repos'})")
    return out


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def score(paths: list[Path]) -> dict[str, tuple[int, int, int]]:
    """Return {type: (true, false, unsure)}; prints the precision table."""
    counts: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for p in paths:
        with p.open() as f:
            for r in csv.DictReader(f):
                lab = r["label"].strip().lower()
                idx = {"y": 0, "n": 1}.get(lab, 2)
                counts[r["type"]][idx] += 1
    print(f"\n{'type':28} {'P':>6}  {'95% CI':>13}  y/n/?")
    print("-" * 64)
    ty = tn = 0
    def _precision(kv: tuple) -> float:
        return -kv[1][0] / max(1, kv[1][0] + kv[1][1])

    for t, (y, n, u) in sorted(counts.items(), key=_precision):
        lo, hi = wilson(y, y + n)
        prec = y / (y + n) if y + n else float("nan")
        print(f"{t:28} {prec:6.2f}  [{lo:.2f}, {hi:.2f}]  {y}/{n}/{u}")
        ty, tn = ty + y, tn + n
    lo, hi = wilson(ty, ty + tn)
    print("-" * 64)
    print(f"{'OVERALL (micro)':28} {ty / max(1, ty + tn):6.2f}  [{lo:.2f}, {hi:.2f}]  {ty}/{tn}")
    return {t: tuple(v) for t, v in counts.items()}  # type: ignore[misc]


def _selfcheck() -> None:
    lo, hi = wilson(8, 10)
    assert 0.49 < lo < 0.45 + 0.1 and 0.94 < hi < 0.97, (lo, hi)
    assert wilson(0, 0) == (0.0, 1.0)


if __name__ == "__main__":
    _selfcheck()
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("repo")
    s.add_argument("--per-type", type=int, default=8)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--state", type=Path, default=None, help="state dir (default: temp)")
    c = sub.add_parser("score")
    c.add_argument("csv", nargs="+", type=Path)
    a = ap.parse_args()
    if a.cmd == "sample":
        sample(a.repo, a.per_type, a.seed, a.state or Path(tempfile.mkdtemp(prefix="archbench-")))
    else:
        score(a.csv)
