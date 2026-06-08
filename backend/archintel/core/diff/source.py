"""Diff acquisition (docs/16 §16.2): from a git base/head pair, a PR URL, or raw text.

Reads head file content via `git show <ref>:<path>` so the overlay can re-chunk the
post-change version. Subprocess git mirrors the cloner; PR fetch uses httpx.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import httpx

_PR_URL_RE = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)")


class DiffError(Exception):
    """Raised when a diff cannot be obtained."""


def _git(path: Path, args: list[str], timeout: int = 60) -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(path), *args],
            capture_output=True, text=True, timeout=timeout, check=True,
        )
        return out.stdout
    except subprocess.CalledProcessError as exc:
        raise DiffError(exc.stderr.strip() or f"git {' '.join(args)} failed") from exc
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise DiffError(str(exc)) from exc


def git_diff(repo_path: Path, base: str, head: str) -> str:
    """Unified diff between two refs in a local clone."""
    return _git(repo_path, ["diff", "--no-color", base, head])


def show_file(repo_path: Path, ref: str, file: str) -> str:
    """Content of `file` at `ref` (empty string if the file doesn't exist there)."""
    try:
        return _git(repo_path, ["show", f"{ref}:{file}"])
    except DiffError:
        return ""


def parse_pr_url(url: str) -> tuple[str, str, int] | None:
    m = _PR_URL_RE.search(url)
    if not m:
        return None
    return m.group(1), m.group(2), int(m.group(3))


def fetch_pr_diff(owner: str, name: str, number: int, token: str = "") -> str:
    """Fetch a PR's unified diff from the GitHub API."""
    headers = {"Accept": "application/vnd.github.v3.diff"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/repos/{owner}/{name}/pulls/{number}"
    try:
        resp = httpx.get(url, headers=headers, timeout=30.0, follow_redirects=True)
    except httpx.HTTPError as exc:
        raise DiffError(f"PR fetch failed: {exc}") from exc
    if resp.status_code >= 400:
        raise DiffError(f"PR fetch http {resp.status_code}: {resp.text[:200]}")
    return resp.text
