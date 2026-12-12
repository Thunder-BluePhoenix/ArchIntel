"""Rich rendering helpers for the CLI."""

from __future__ import annotations

from rich.console import Console, Group
from rich.table import Table

console = Console()
err_console = Console(stderr=True)

_SEV_STYLE = {"critical": "bold red", "high": "red", "medium": "yellow", "low": "dim"}


def repos_table(repos: list[dict]) -> Table:
    t = Table(title="Indexed repos", show_lines=False)
    t.add_column("repo_id", style="cyan", no_wrap=True)
    t.add_column("owner/name")
    t.add_column("state")
    t.add_column("chunks", justify="right")
    for r in repos:
        t.add_row(r["repo_id"][:12], f"{r['owner']}/{r['name']}", r["state"],
                  str(r.get("chunk_count", 0)))
    return t


def status_line(st: dict) -> str:
    state = st["state"]
    pct = int(round(st.get("progress", 0) * 100))
    detail = st.get("step_detail") or st.get("error") or ""
    color = "green" if state == "ready" else "red" if state == "failed" else "yellow"
    return f"[{color}]{state}[/] {pct}%  {detail}".rstrip()


def citations_table(cits: list[dict]) -> Table:
    t = Table(show_header=True, header_style="dim", box=None, padding=(0, 1))
    t.add_column("#", justify="right", style="dim")
    t.add_column("symbol", style="cyan")
    t.add_column("location", style="dim")
    t.add_column("via", style="magenta")
    for i, c in enumerate(cits, 1):
        loc = f"{c['file']}:{c['start_line']}-{c['end_line']}"
        t.add_row(str(i), c["symbol_path"], loc, c.get("via") or "vector")
    return t


def gaps_table(page: dict) -> Table:
    t = Table(title=f"Gaps ({page.get('total', len(page.get('gaps', [])))})")
    t.add_column("severity")
    t.add_column("type", style="cyan")
    t.add_column("title")
    t.add_column("score", justify="right")
    for g in page.get("gaps", []):
        sev = g["severity"]
        t.add_row(f"[{_SEV_STYLE.get(sev, 'white')}]{sev}[/]", g["type"], g["title"],
                  f"{g.get('score', 0):.2f}")
    return t


def graph_summary(slice_: dict) -> Table:
    t = Table(title=f"Graph ({slice_['level']} level)")
    t.add_column("metric")
    t.add_column("value", justify="right")
    stats = slice_.get("stats", {})
    t.add_row("nodes", str(stats.get("node_count", len(slice_.get("nodes", [])))))
    t.add_row("edges", str(stats.get("edge_count", len(slice_.get("edges", [])))))
    if "external_node_count" in stats:
        t.add_row("external nodes", str(stats["external_node_count"]))
    if slice_.get("focus"):
        t.add_row("focus", slice_["focus"])
    t.add_row("truncated", str(slice_.get("truncated", False)))
    return t


def graph_to_dot(slice_: dict) -> str:
    """Render a slice as Graphviz DOT (for `--export dot`)."""
    lines = ["digraph archintel {", '  rankdir=LR; node [shape=box, fontsize=10];']
    for n in slice_.get("nodes", []):
        label = n.get("name", n["id"]).replace('"', "'")
        shape = "ellipse" if n.get("type") == "external" else "box"
        lines.append(f'  "{n["id"]}" [label="{label}", shape={shape}];')
    for e in slice_.get("edges", []):
        style = "dashed" if e.get("external") else "solid"
        lines.append(f'  "{e["source"]}" -> "{e["target"]}" [style={style}];')
    lines.append("}")
    return "\n".join(lines)


def _is_test_symbol(symbol_path: str) -> bool:
    return any(seg == "tests" or seg.startswith("test_") for seg in symbol_path.split("."))


def _test_name(symbol_path: str) -> str:
    """The `test_*` function a caller belongs to (not a helper nested inside it)."""
    segs = symbol_path.split(".")
    return next((s for s in reversed(segs) if s.startswith("test_")), segs[-1])


def blast_report(resp: dict, show: int = 8) -> Group:
    """Blast radius of a change, split into library code vs the tests that exercise it."""
    st = resp.get("diff_stats", {})
    br = resp.get("blast_radius", {})
    callers = [*br.get("direct_callers", []), *br.get("indirect_callers", [])]
    direct = set(br.get("direct_callers", []))
    # direct callers first, then the package itself, then examples/scripts
    lib = sorted((c for c in callers if not _is_test_symbol(c)),
                 key=lambda c: (c not in direct, not c.startswith(("src.", c.split(".")[0] + "."))
                                or c.startswith(("examples.", "docs.", "scripts.")), c))
    tests = sorted({_test_name(c) for c in callers if _is_test_symbol(c)},
                   key=lambda n: (not n.startswith("test_"), n))
    out: list = [
        (f"[bold]{st.get('files_changed', 0)} file(s)[/] changed "
         f"([green]+{st.get('additions', 0)}[/] [red]-{st.get('deletions', 0)}[/])"),
        (f"[bold]Blast radius:[/] {len(callers)} symbols "
         f"({len(direct)} direct, {len(callers) - len(direct)} transitive)"),
    ]
    t = Table(show_header=True, box=None, pad_edge=False)
    t.add_column("", width=2)
    t.add_column(f"code that calls it ({len(lib)})", style="cyan")
    for c in lib[:show]:
        t.add_row("[yellow]●[/]" if c in direct else "[dim]○[/]", c)
    if len(lib) > show:
        t.add_row("", f"[dim]… {len(lib) - show} more[/]")
    out.append(t)
    out.append(f"[bold]Tests that exercise it:[/] {len(tests)}"
               + (f"  [dim](e.g. {', '.join(tests[:3])})[/]" if tests else ""))
    gd = resp.get("gap_delta", {})
    intro, resolved = gd.get("introduced", []), gd.get("resolved", [])
    if intro or resolved:
        out.append(f"[bold]Gap delta:[/] [red]+{len(intro)} introduced[/]  "
                   f"[green]-{len(resolved)} resolved[/]")
        out.extend(f"  [red]+[/] {g['title']}" for g in intro[:show])
    else:
        out.append("[bold]Gap delta:[/] no gaps introduced or resolved")
    return Group(*out)
