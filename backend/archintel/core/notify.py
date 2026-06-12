"""Outbound health-delta notifications (docs/18 §18.4).

POSTs a Slack/Discord-compatible message to NOTIFY_WEBHOOK_URL when a re-index causes
the overall health score to change by at least HEALTH_NOTIFY_DELTA points.
Silently no-ops if the URL is unset or the HTTP call fails (notification is best-effort).
"""

from __future__ import annotations

import structlog

log = structlog.get_logger(__name__)


def notify_health_delta(
    *,
    repo_name: str,
    commit_sha: str,
    before: float | None,
    after: float,
    webhook_url: str,
    min_delta: float = 5.0,
) -> None:
    """POST a Slack/Discord message if the health delta exceeds the threshold.

    before=None means first-ever index (always notify so users know it's ready).
    Fires on both drops and significant recoveries.
    """
    if not webhook_url:
        return
    if before is not None and abs(after - before) < min_delta:
        return

    if before is None:
        icon, verb = "✅", f"indexed for the first time → health score **{after:.0f}**"
    elif after < before:
        drop = before - after
        icon, verb = "⚠️", (
            f"health dropped **{before:.0f} → {after:.0f}**"
            f" (−{drop:.0f} pts) after push `{commit_sha[:8]}`"
        )
    else:
        rise = after - before
        icon, verb = "✅", (
            f"health recovered **{before:.0f} → {after:.0f}**"
            f" (+{rise:.0f} pts) after push `{commit_sha[:8]}`"
        )

    text = f"{icon}  `{repo_name}` {verb}"
    _post(webhook_url, text)


def _post(url: str, text: str) -> None:
    try:
        import httpx
        httpx.post(url, json={"text": text}, timeout=5.0)
    except Exception as exc:  # noqa: BLE001 - notification is best-effort
        log.warning("notify.failed", url=url[:40], error=str(exc))
