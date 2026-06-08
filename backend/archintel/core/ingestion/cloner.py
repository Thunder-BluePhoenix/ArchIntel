"""Repo cloning + SHA pinning (docs/06 §6.1 step 1).

Phase 0: shallow clone via the `git` CLI into REPO_CACHE_DIR, resolving the ref to a
concrete commit SHA. A local filesystem path is accepted directly (no clone) so tests
and offline use need no network.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from archintel.core.ids import parse_repo_url


class CloneError(Exception):
    """Raised when a clone fails (auth, timeout, not found)."""


@dataclass
class ClonedRepo:
    owner: str
    name: str
    ref: str
    commit_sha: str
    path: Path


def _run_git(args: list[str], cwd: Path | None = None, timeout: int = 300) -> str:
    try:
        out = subprocess.run(
            ["git", *args],
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=True,
        )
        return out.stdout.strip()
    except subprocess.TimeoutExpired as exc:
        raise CloneError(f"git {' '.join(args)} timed out") from exc
    except subprocess.CalledProcessError as exc:
        raise CloneError(exc.stderr.strip() or f"git {' '.join(args)} failed") from exc
    except OSError as exc:
        raise CloneError(str(exc)) from exc


class Cloner:
    """Clone (or reuse) a repo at a pinned SHA into the cache dir."""

    def __init__(self, cache_dir: str, github_token: str = "", timeout_s: int = 300) -> None:
        self._cache = Path(cache_dir)
        self._cache.mkdir(parents=True, exist_ok=True)
        self._token = github_token
        self._timeout = timeout_s

    def _auth_url(self, repo_url: str) -> str:
        """Inject a token into an https GitHub URL for private repos."""
        if self._token and repo_url.startswith("https://github.com/"):
            return repo_url.replace(
                "https://github.com/", f"https://x-access-token:{self._token}@github.com/"
            )
        return repo_url

    def workdir(self, repo_url: str) -> Path | None:
        """Return the working directory for an already-cloned (or local) repo, else None.

        Used by diff-aware chat (docs/16) to run `git diff`/`git show` without re-cloning.
        """
        local = Path(repo_url).expanduser()
        if local.exists() and local.is_dir():
            return local
        owner, name = parse_repo_url(repo_url)
        dest = self._cache / owner / name
        return dest if dest.exists() else None

    def clone(self, repo_url: str, ref: str | None) -> ClonedRepo:
        """Clone the repo (or use a local path) and resolve the commit SHA."""
        owner, name = parse_repo_url(repo_url)

        # Local path: use in place (no clone, no SHA pin if not a git repo).
        local = Path(repo_url).expanduser()
        if local.exists() and local.is_dir():
            sha = "local"
            if (local / ".git").exists():
                try:
                    sha = _run_git(["rev-parse", "HEAD"], cwd=local, timeout=self._timeout)
                except CloneError:
                    sha = "local"
            return ClonedRepo(owner, name, ref or "local", sha, local)

        dest = self._cache / owner / name
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)

        args = ["clone", "--depth", "1", "--filter=blob:none"]
        if ref:
            args += ["--branch", ref]
        args += [self._auth_url(repo_url), str(dest)]
        _run_git(args, timeout=self._timeout)

        sha = _run_git(["rev-parse", "HEAD"], cwd=dest, timeout=self._timeout)
        resolved_ref = ref or _run_git(
            ["rev-parse", "--abbrev-ref", "HEAD"], cwd=dest, timeout=self._timeout
        )
        return ClonedRepo(owner, name, resolved_ref, sha, dest)
