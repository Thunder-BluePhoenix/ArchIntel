"""Webhook signature verification + push gating (docs/18 §18.3–18.5).

Pure/framework-free: the API route reads the raw body + headers and enqueues the re-index;
this module validates the HMAC signature (constant-time), checks IP allowlists (docs/18 §18.5),
and decides whether a push should trigger a re-index (registered repo + tracked branch).
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
from dataclasses import dataclass


def verify_signature(secret: str, body: bytes, header: str | None) -> bool:
    """Constant-time HMAC-SHA256 check of the `X-Hub-Signature-256` header."""
    if not secret or not header:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header)


def check_ip_allowlist(client_ip: str | None, allowlist: str) -> bool:
    """Return True if client_ip is in the allowlist (or allowlist is empty/disabled).

    allowlist: comma-separated IP addresses or CIDR ranges
    (e.g. "192.30.252.0/22,185.199.108.0/22").
    Empty string = allow all.
    """
    if not allowlist or not allowlist.strip():
        return True
    if not client_ip:
        return False
    try:
        addr = ipaddress.ip_address(client_ip)
    except ValueError:
        return False
    for entry in allowlist.split(","):
        entry = entry.strip()
        if not entry:
            continue
        try:
            net = ipaddress.ip_network(entry, strict=False)
            if addr in net:
                return True
        except ValueError:
            if entry == client_ip:
                return True
    return False


@dataclass
class PushDecision:
    should_reindex: bool
    reason: str
    repo_url: str | None = None
    ref: str | None = None
    before: str | None = None
    after: str | None = None


def _branch(ref: str | None) -> str | None:
    if ref and ref.startswith("refs/heads/"):
        return ref[len("refs/heads/"):]
    return None


def decide_push(payload: dict, is_registered, tracked_branch_of) -> PushDecision:
    """Decide whether a push event should re-index.

    `is_registered(repo_url, branch) -> bool` and `tracked_branch_of(repo_url) -> str|None`
    are injected so this stays framework-free (the route wires them to the registry).
    """
    repo = payload.get("repository") or {}
    repo_url = repo.get("html_url") or repo.get("clone_url")
    branch = _branch(payload.get("ref"))
    before = payload.get("before")
    after = payload.get("after")
    if not repo_url or branch is None:
        return PushDecision(False, "not a branch push")
    if not is_registered(repo_url, branch):
        return PushDecision(False, "repo/branch not registered", repo_url, branch, before, after)
    tracked = tracked_branch_of(repo_url)
    if tracked and tracked not in ("local", branch):
        return PushDecision(
            False, f"push to {branch}, tracking {tracked}", repo_url, branch, before, after
        )
    if after and set(after) == {"0"}:  # branch deleted
        return PushDecision(False, "branch deleted", repo_url, branch, before, after)
    return PushDecision(True, "webhook", repo_url, branch, before, after)
