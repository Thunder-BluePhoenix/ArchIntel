"""archintel-agent CLI — chat/tools/providers sub-commands (doc 31 §31.10)."""

from __future__ import annotations

import argparse
import sys


def cmd_providers(args: argparse.Namespace) -> None:  # noqa: ARG001
    from archintel.config import get_settings
    from archintel.core.agent.factory import ADAPTER_NAMES

    settings = get_settings()
    default = settings.agent_llm_provider or settings.llm_provider
    model_map = {
        "groq": settings.groq_model,
        "anthropic": settings.agent_anthropic_model,
        "openai": settings.agent_openai_model,
        "ollama": settings.agent_ollama_model,
    }
    cred_map = {
        "groq": bool(settings.groq_api_key),
        "anthropic": bool(settings.anthropic_api_key),
        "openai": bool(settings.agent_openai_api_key),
        "ollama": True,
    }
    print(f"Default provider: {default}\n")
    for name in ADAPTER_NAMES:
        cred = "✓" if cred_map[name] else "✗ (no key)"
        marker = " ← default" if name == default else ""
        print(f"  {name:12s} {model_map[name]:40s} {cred}{marker}")


def cmd_tools(args: argparse.Namespace) -> None:  # noqa: ARG001
    from archintel.core.agent.registry import build_default_registry

    registry = build_default_registry()
    tools = registry.all_tools()
    print(f"{len(tools)} tools registered:\n")
    for t in sorted(tools, key=lambda x: x.name):
        print(f"  {t.name}")
        if t.description:
            first_line = t.description.split("\n")[0][:72]
            print(f"    {first_line}")


def cmd_chat(args: argparse.Namespace) -> None:
    from archintel.config import get_settings
    from archintel.core.agent.factory import build_adapter, default_adapter
    from archintel.core.agent.loop import AgentLoop
    from archintel.core.agent.registry import build_default_registry
    from archintel.core.agent.types import DoneEvent, ErrorEvent, TokenEvent, ToolCallEvent

    settings = get_settings()
    registry = build_default_registry()

    adapter = build_adapter(args.provider, settings) if args.provider else default_adapter(settings)
    loop = AgentLoop(adapter, registry, max_rounds=args.rounds)

    print(f"ArchIntel Agent ({adapter.name} / {adapter.model})")
    print("Type your question, Ctrl-C or empty line to quit.\n")

    while True:
        try:
            question = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not question:
            break

        sys.stdout.write("agent> ")
        sys.stdout.flush()

        for event in loop.stream(question):
            if isinstance(event, ToolCallEvent):
                sys.stdout.write(f"\n  [calling {event.tool}]")
                sys.stdout.flush()
            elif isinstance(event, TokenEvent):
                sys.stdout.write(event.delta)
                sys.stdout.flush()
            elif isinstance(event, DoneEvent):
                print(f"\n\n  [{event.rounds} round(s)"
                      + (f", ${event.cost_usd:.4f}" if event.cost_usd else "") + "]")
            elif isinstance(event, ErrorEvent):
                print(f"\n  [error: {event.message}]")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="archintel-agent",
        description="ArchIntel agentic loop CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("providers", help="List configured LLM providers")
    sub.add_parser("tools", help="List available MCP tools")

    chat_p = sub.add_parser("chat", help="Interactive agentic chat")
    chat_p.add_argument(
        "--provider", default="", help="LLM provider (groq/anthropic/openai/ollama)"
    )
    chat_p.add_argument("--rounds", type=int, default=8, help="Max agent rounds")

    args = parser.parse_args()
    if args.command == "providers":
        cmd_providers(args)
    elif args.command == "tools":
        cmd_tools(args)
    elif args.command == "chat":
        cmd_chat(args)
