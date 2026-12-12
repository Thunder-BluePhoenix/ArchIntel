"""Dual-mode client: in-process `core` engine (LocalClient) or HTTP backend (ApiClient).

Both return plain dicts so the render layer is mode-agnostic. The chat methods stream
tokens via an `on_token` callback and return the final response dict.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Callable, Protocol

import httpx

TokenCb = Callable[[str], None]


class CliError(RuntimeError):
    """User-facing CLI error (clean message, no traceback)."""


class Client(Protocol):
    def list_repos(self) -> list[dict]: ...
    def index(self, repo: str, ref: str | None) -> dict: ...
    def status(self, repo_id: str) -> dict: ...
    def chat(self, repo_id: str, message: str, on_token: TokenCb) -> dict: ...
    def gaps(self, repo_id: str, family: str | None, severity: str | None, limit: int) -> dict: ...
    def graph(self, repo_id: str, level: str, focus: str | None, depth: int) -> dict: ...
    def review(self, repo_id: str, diff: str, question: str, answer: bool) -> dict: ...
    def close(self) -> None: ...


# ── in-process ──
class LocalClient:
    """Runs the engine directly (no server). Imports the backend package lazily."""

    def __init__(self, provider: str | None = None) -> None:
        try:
            from archintel.config import Settings
            from archintel.core.engine import ArchIntelEngine
        except ImportError as exc:  # pragma: no cover - env-dependent
            raise CliError(
                "in-process mode needs the backend installed: `uv pip install -e backend` "
                "(or use `--api http://localhost:8000`)."
            ) from exc
        settings = Settings()
        if provider:
            settings = settings.model_copy(update={"llm_provider": provider})
        self._engine = ArchIntelEngine(settings)

    def list_repos(self) -> list[dict]:
        return [r.model_dump() for r in self._engine.list_indexed()]

    def index(self, repo: str, ref: str | None) -> dict:
        rec = self._engine.index(repo, ref)
        return rec.model_dump()

    def status(self, repo_id: str) -> dict:
        return self._engine.status(repo_id).model_dump()

    def chat(self, repo_id: str, message: str, on_token: TokenCb) -> dict:
        from archintel.core.models.chat import ChatRequest

        req = ChatRequest(repo_id=repo_id, message=message, stream=True)

        async def run() -> dict:
            final: dict | None = None
            async for event, payload in self._engine.chat_stream(req):
                if event == "token":
                    on_token(str(payload))
                elif event == "error":
                    msg = payload.get("message") if isinstance(payload, dict) else str(payload)
                    raise CliError(f"chat error: {msg}")
                elif event == "done":
                    final = payload.model_dump()  # type: ignore[union-attr]
            if final is None:
                raise CliError("chat produced no response")
            return final

        return asyncio.run(run())

    def gaps(self, repo_id: str, family: str | None, severity: str | None, limit: int) -> dict:
        page = self._engine.gaps(repo_id, family=family, min_severity=severity, limit=limit)
        return {
            "gaps": [g.model_dump(mode="json") for g in page.gaps],
            "total": page.total,
            "counts_by_family": page.counts_by_family,
            "counts_by_severity": page.counts_by_severity,
        }

    def graph(self, repo_id: str, level: str, focus: str | None, depth: int) -> dict:
        return self._engine.graph_slice(
            repo_id, level=level, focus=focus, depth=depth
        ).model_dump()

    def review(self, repo_id: str, diff: str, question: str, answer: bool) -> dict:
        from archintel.core.models.diff import DiffChatRequest

        req = DiffChatRequest(repo_id=repo_id, message=question, diff=diff, answer=answer)
        return self._engine.diff_chat(req).model_dump(mode="json")

    def close(self) -> None:  # nothing to close
        pass


# ── HTTP ──
class ApiClient:
    """Talks to a running backend over HTTP."""

    def __init__(self, base_url: str) -> None:
        self._base = base_url.rstrip("/") + "/api/v1"
        self._http = httpx.Client(timeout=60.0)

    def _get(self, path: str, **kw) -> dict:
        return self._unwrap(self._http.get(f"{self._base}{path}", **kw))

    def _post(self, path: str, body: dict) -> dict:
        return self._unwrap(self._http.post(f"{self._base}{path}", json=body))

    @staticmethod
    def _unwrap(res: httpx.Response) -> dict:
        if res.status_code >= 400:
            try:
                msg = res.json()["error"]["message"]
            except Exception:  # noqa: BLE001
                msg = res.text or res.reason_phrase
            raise CliError(f"{res.status_code}: {msg}")
        return res.json()

    def list_repos(self) -> list[dict]:
        res = self._http.get(f"{self._base}/repos")
        if res.status_code >= 400:
            raise CliError(self._unwrap(res).get("message", "failed"))
        return res.json()

    def index(self, repo: str, ref: str | None) -> dict:
        started = self._post("/index-repo", {"repo_url": repo, "ref": ref})
        repo_id = started["repo_id"]
        # poll to terminal state; tolerate a brief 404 race before the registry row appears
        deadline = time.time() + 10
        while True:
            try:
                st = self._get(f"/repo-status/{repo_id}")
            except CliError as e:
                if str(e).startswith("404") and time.time() < deadline:
                    time.sleep(0.5)
                    continue
                raise
            if st["state"] in ("ready", "failed"):
                return {"repo_id": repo_id, **st}
            time.sleep(1.0)

    def status(self, repo_id: str) -> dict:
        return self._get(f"/repo-status/{repo_id}")

    def chat(self, repo_id: str, message: str, on_token: TokenCb) -> dict:
        final: dict | None = None
        with self._http.stream(
            "POST", f"{self._base}/chat",
            json={"repo_id": repo_id, "message": message, "stream": True},
            headers={"accept": "text/event-stream"},
        ) as res:
            if res.status_code >= 400:
                res.read()
                raise CliError(f"chat failed ({res.status_code})")
            event = "message"
            data: list[str] = []
            for line in res.iter_lines():
                if line == "":
                    final = _dispatch(event, data, on_token) or final
                    event, data = "message", []
                elif line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data.append(line[5:].strip())
        if final is None:
            raise CliError("chat produced no response")
        return final

    def gaps(self, repo_id: str, family: str | None, severity: str | None, limit: int) -> dict:
        params: dict = {"limit": limit}
        if family:
            params["family"] = family
        if severity:
            params["severity"] = severity
        return self._get(f"/repo-gaps/{repo_id}", params=params)

    def graph(self, repo_id: str, level: str, focus: str | None, depth: int) -> dict:
        params: dict = {"level": level, "depth": depth}
        if focus:
            params["focus"] = focus
        return self._get(f"/repo-graph/{repo_id}", params=params)

    def review(self, repo_id: str, diff: str, question: str, answer: bool) -> dict:
        body = {"repo_id": repo_id, "message": question, "diff": diff, "answer": answer,
                "stream": False}
        return self._post("/diff-chat", body)

    def close(self) -> None:
        self._http.close()


def _dispatch(event: str, data: list[str], on_token: TokenCb) -> dict | None:
    if not data:
        return None
    try:
        parsed = json.loads("\n".join(data))
    except json.JSONDecodeError:
        return None
    if event == "token":
        on_token(parsed.get("delta", ""))
    elif event == "error":
        raise CliError(f"chat error: {parsed.get('message')}")
    elif event == "done":
        return parsed
    return None


def make_client(local: bool, api: str | None, provider: str | None) -> Client:
    """Build the right client: ApiClient if `api` given, else LocalClient."""
    if api:
        return ApiClient(api)
    return LocalClient(provider=provider)


def resolve_repo(client: Client, arg: str) -> str:
    """Resolve a repo_id from a repo_id, `owner/name`, or bare `name` (must be indexed)."""
    repos = client.list_repos()
    if not repos:
        raise CliError("no repos indexed yet — run `archintel index <url-or-path>` first.")
    by_id = {r["repo_id"]: r for r in repos}
    if arg in by_id:
        return arg
    low = arg.lower()
    matches = [
        r for r in repos
        if r["name"].lower() == low or f"{r['owner']}/{r['name']}".lower() == low
    ]
    if len(matches) == 1:
        return matches[0]["repo_id"]
    if len(matches) > 1:
        ids = ", ".join(m["repo_id"][:8] for m in matches)
        raise CliError(f"'{arg}' is ambiguous ({len(matches)} repos: {ids}); use a repo_id.")
    raise CliError(f"no indexed repo matches '{arg}'. Try `archintel repos` to list them.")
