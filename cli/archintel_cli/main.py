"""`archintel` CLI entry point (Typer)."""

from __future__ import annotations

import json
import sys
from typing import Optional

import typer

from archintel_cli import __version__
from archintel_cli.client import CliError, Client, make_client, resolve_repo
from archintel_cli.render import (
    blast_report,
    citations_table,
    console,
    err_console,
    gaps_table,
    graph_summary,
    graph_to_dot,
    repos_table,
    status_line,
)

app = typer.Typer(add_completion=False, help="Chat with any repository — AST-aware, grounded.")


@app.callback()
def _main(
    ctx: typer.Context,
    api: Optional[str] = typer.Option(
        None, "--api", help="Backend URL (e.g. http://localhost:8000). Omit for in-process mode."
    ),
    local: bool = typer.Option(False, "--local", help="Force in-process mode (default)."),
    provider: Optional[str] = typer.Option(
        None, "--provider", help="LLM provider override (claude|groq|…) for in-process mode."
    ),
) -> None:
    ctx.obj = {"api": api, "local": local, "provider": provider}


def _client(ctx: typer.Context) -> Client:
    o = ctx.obj
    return make_client(local=o["local"], api=o["api"], provider=o["provider"])


def _run(fn) -> None:
    """Run a command body, turning CliError into a clean non-zero exit."""
    try:
        fn()
    except CliError as e:
        err_console.print(f"[red]✗[/] {e}")
        raise typer.Exit(1) from None


@app.command()
def version() -> None:
    """Print the CLI version."""
    console.print(f"archintel {__version__}")


@app.command()
def repos(ctx: typer.Context) -> None:
    """List indexed repos."""
    def body() -> None:
        client = _client(ctx)
        rs = client.list_repos()
        if not rs:
            console.print("[dim]no repos indexed yet.[/]")
            return
        console.print(repos_table(rs))
    _run(body)


@app.command()
def index(
    ctx: typer.Context,
    repo: str = typer.Argument(..., help="GitHub URL or local path."),
    ref: Optional[str] = typer.Option(None, "--ref", help="Branch/tag/commit."),
) -> None:
    """Index a repository (blocks until ready)."""
    def body() -> None:
        client = _client(ctx)
        with console.status(f"Indexing {repo}…", spinner="dots"):
            res = client.index(repo, ref)
        rid = res.get("repo_id", "?")
        state = res.get("state", "?")
        if state == "failed":
            raise CliError(res.get("error") or "indexing failed")
        console.print(f"[green]✓[/] {rid}  ({res.get('chunk_count', 0)} chunks)")
        console.print(f"  chat:  [cyan]archintel chat {rid[:12]} \"…\"[/]")
    _run(body)


@app.command()
def status(ctx: typer.Context, repo: str = typer.Argument(...)) -> None:
    """Show indexing status for a repo."""
    def body() -> None:
        client = _client(ctx)
        rid = resolve_repo(client, repo)
        console.print(status_line(client.status(rid)))
    _run(body)


@app.command()
def chat(
    ctx: typer.Context,
    repo: str = typer.Argument(..., help="repo_id, owner/name, or name."),
    message: Optional[str] = typer.Argument(None, help="Question (omit for an interactive REPL)."),
) -> None:
    """Ask a question (single-shot) or start an interactive session."""
    def body() -> None:
        client = _client(ctx)
        rid = resolve_repo(client, repo)
        if message:
            _ask(client, rid, message)
            return
        console.print("[dim]Interactive chat — empty line or Ctrl-D to exit.[/]")
        while True:
            try:
                q = console.input("[bold green]› [/]").strip()
            except (EOFError, KeyboardInterrupt):
                console.print()
                break
            if not q:
                break
            _ask(client, rid, q)
    _run(body)


def _ask(client: Client, rid: str, q: str) -> None:
    def on_token(d: str) -> None:
        sys.stdout.write(d)
        sys.stdout.flush()

    final = client.chat(rid, q, on_token)
    sys.stdout.write("\n")
    cits = final.get("citations", [])
    if cits:
        console.print(citations_table(cits))
    cost = final.get("estimated_cost_usd")
    if cost:
        console.print(f"[dim]~${cost:.4f} · {final.get('model_used', '')}[/]")


@app.command()
def gaps(
    ctx: typer.Context,
    repo: str = typer.Argument(...),
    family: Optional[str] = typer.Option(None, "--family", help="coverage|consistency|staleness"),
    severity: Optional[str] = typer.Option(None, "--severity", help="low|medium|high|critical"),
    limit: int = typer.Option(20, "--limit"),
) -> None:
    """List detected gaps (negative retrieval)."""
    def body() -> None:
        client = _client(ctx)
        rid = resolve_repo(client, repo)
        page = client.gaps(rid, family, severity, limit)
        if not page.get("gaps"):
            console.print("[green]no gaps matched.[/]")
            return
        console.print(gaps_table(page))
    _run(body)


@app.command()
def graph(
    ctx: typer.Context,
    repo: str = typer.Argument(...),
    level: str = typer.Option("module", "--level", help="module|symbol"),
    focus: Optional[str] = typer.Option(None, "--focus", help="symbol to center on (symbol level)"),
    depth: int = typer.Option(2, "--depth"),
    export: Optional[str] = typer.Option(None, "--export", help="dot|json (prints to stdout)"),
) -> None:
    """Show the call/architecture graph (summary, or export DOT/JSON)."""
    def body() -> None:
        client = _client(ctx)
        rid = resolve_repo(client, repo)
        sl = client.graph(rid, level, focus, depth)
        if export == "json":
            console.print_json(json.dumps(sl))
        elif export == "dot":
            print(graph_to_dot(sl))
        else:
            console.print(graph_summary(sl))
    _run(body)


@app.command()
def review(
    ctx: typer.Context,
    repo: str = typer.Argument(...),
    diff: str = typer.Option("-", "--diff", help="unified diff file, or - for stdin"),
    question: str = typer.Option("What does this change affect?", "--ask"),
    no_answer: bool = typer.Option(
        False, "--no-answer", help="blast radius + gap delta only: no LLM call, works offline"
    ),
) -> None:
    """Review a change: blast radius, tests to re-run, gaps introduced/resolved."""
    def body() -> None:
        if diff == "-":
            text = sys.stdin.read()
        else:
            with open(diff, encoding="utf-8") as fh:
                text = fh.read()
        if not text.strip():
            raise CliError("empty diff (pipe `git diff` in, or pass --diff FILE)")
        client = _client(ctx)
        rid = resolve_repo(client, repo)
        resp = client.review(rid, text, question, answer=not no_answer)
        console.print(blast_report(resp))
        if resp.get("answer"):
            console.print()
            console.print(resp["answer"])
    _run(body)


if __name__ == "__main__":
    app()
