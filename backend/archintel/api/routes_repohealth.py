"""GET /repo-health/{repo_id} (+ /badge) — repo health score (docs/17 §17.5, §17.4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from archintel.core.engine import ArchIntelEngine
from archintel.core.models.health import HealthReport
from archintel.deps import get_engine

router = APIRouter()


@router.get("/repo-health/{repo_id}", response_model=HealthReport)
def repo_health(repo_id: str, engine: ArchIntelEngine = Depends(get_engine)) -> HealthReport:
    """Full health report: overall + sub-scores + trend + draggers."""
    return engine.health_report(repo_id)


def _color(score: float | None) -> str:
    if score is None:
        return "#9e9e9e"
    if score >= 80:
        return "#4c1"      # green
    if score >= 60:
        return "#dfb317"   # yellow
    if score >= 40:
        return "#fe7d37"   # orange
    return "#e05d44"       # red


def _badge_svg(label: str, value: str, color: str) -> str:
    """A minimal shields.io-style flat SVG badge (no external deps, docs/17 §17.4)."""
    lw, vw = 92, 38   # label / value widths (approx, monospace-ish)
    total = lw + vw
    grad = (
        '<linearGradient id="s" x2="0" y2="100%">'
        '<stop offset="0" stop-color="#bbb" stop-opacity=".1"/>'
        '<stop offset="1" stop-opacity=".1"/></linearGradient>'
    )
    font = 'font-family="Verdana,Geneva,sans-serif" font-size="11"'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total}" height="20" '
        f'role="img" aria-label="{label}: {value}">\n'
        f"  {grad}\n"
        f'  <rect rx="3" width="{total}" height="20" fill="#555"/>\n'
        f'  <rect rx="3" x="{lw}" width="{vw}" height="20" fill="{color}"/>\n'
        f'  <rect rx="3" width="{total}" height="20" fill="url(#s)"/>\n'
        f'  <g fill="#fff" text-anchor="middle" {font}>\n'
        f'    <text x="{lw / 2}" y="14">{label}</text>\n'
        f'    <text x="{lw + vw / 2}" y="14">{value}</text>\n'
        f"  </g>\n</svg>"
    )


@router.get("/repo-health/{repo_id}/badge")
def repo_health_badge(
    repo_id: str, engine: ArchIntelEngine = Depends(get_engine)
) -> Response:
    """SVG health badge for READMEs (docs/17 §17.4). Color-coded by score tier."""
    report = engine.health_report(repo_id)
    value = "—" if report.overall is None else str(round(report.overall))
    svg = _badge_svg("ArchIntel Health", value, _color(report.overall))
    return Response(
        content=svg,
        media_type="image/svg+xml",
        headers={"Cache-Control": "max-age=300"},
    )
