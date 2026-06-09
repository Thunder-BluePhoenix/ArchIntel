"""Extract API endpoints a chunk *serves* vs *calls* (docs/13 §13.4).

Language-agnostic regex over chunk code — enough to link a frontend that does
`fetch("/api/users/42")` to a backend that declares `@router.get("/api/users/{id}")`,
across two separate repos, **without any configured HTTP link**. Paths are normalized so
path params (`{id}`, `:id`, `${x}`) and query strings don't block the match.
"""

from __future__ import annotations

import re

# backend: a route is *served* — decorator or call like .get("/path"), .route("/path")
_PROVIDE_RE = re.compile(
    r"""(?:@\w[\w.]*\.|\.|@)(?:get|post|put|patch|delete|route|head|options)\s*\(\s*"""
    r"""["'`]([^"'`]+)["'`]""",
    re.IGNORECASE,
)
# frontend: a route is *consumed* — fetch("…"), axios.get("…"), axios("…"), request("…")
_CONSUME_RE = re.compile(
    r"""(?:\bfetch|\baxios(?:\.\w+)?|\brequest|\bhttp\.\w+|\$http\.\w+)\s*\(\s*"""
    r"""["'`]([^"'`]+)["'`]""",
    re.IGNORECASE,
)
# also catch explicit url: "…" / baseURL + path patterns used by api clients
_URL_FIELD_RE = re.compile(r"""\burl\s*[:=]\s*["'`]([^"'`]+)["'`]""", re.IGNORECASE)

_PARAM_RE = re.compile(r"\{[^}/]+\}|:[A-Za-z_][\w]*|\$\{[^}]+\}")


def normalize_route(raw: str) -> str | None:
    """Normalize a URL/path for cross-repo matching, or None if it isn't a usable API path."""
    p = raw.strip()
    p = re.sub(r"^[a-zA-Z]+://[^/]+", "", p)   # strip scheme+host → path only
    p = p.split("?", 1)[0].split("#", 1)[0]    # drop query/fragment
    if not p.startswith("/"):
        return None                            # relative asset / non-path string
    p = _PARAM_RE.sub("*", p)                  # {id} / :id / ${x} → wildcard
    p = re.sub(r"//+", "/", p).rstrip("/")
    return p or "/"


def extract_routes(code: str) -> tuple[list[str], list[str]]:
    """Return (provided_routes, consumed_routes) found in a chunk's source."""
    provided: set[str] = set()
    consumed: set[str] = set()
    for m in _PROVIDE_RE.finditer(code):
        n = normalize_route(m.group(1))
        if n:
            provided.add(n)
    for rx in (_CONSUME_RE, _URL_FIELD_RE):
        for m in rx.finditer(code):
            n = normalize_route(m.group(1))
            if n:
                consumed.add(n)
    return sorted(provided), sorted(consumed)


def routes_match(consumed: str, provided: str) -> bool:
    """True if a consumed path matches a served route (segment-wise, `*` wildcards)."""
    cs, ps = consumed.split("/"), provided.split("/")
    if len(cs) != len(ps):
        return False
    return all(c == p or c == "*" or p == "*" for c, p in zip(cs, ps, strict=False))
