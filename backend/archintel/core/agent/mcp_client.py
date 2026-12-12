"""MCPClient — calls MCP tool functions (doc 31 §31.5).

In-process mode: calls archintel.mcp.tools.* functions directly — no subprocess,
no protocol overhead. External servers would use stdio/HTTP transport (future).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
from typing import Any

from mcp.server.mcpserver import Context

from archintel.core.agent.types import MCPTool


class InProcessMCPClient:
    """Calls ArchIntel MCP tool functions directly (no subprocess or HTTP hop).

    MCPServer (mcp>=2) stores Tool objects (not plain callables) in _tool_manager._tools.
    Each Tool has .fn (the raw function), .description, .parameters (JSON schema),
    and an async .run(arguments, context) method that handles sync/async uniformly.
    We invoke via .run() (raw result, not converted to MCP content) and bridge the
    event-loop boundary when needed.
    """

    def __init__(self, mcp_app: Any) -> None:
        self._mcp = mcp_app

    def list_tools(self) -> list[MCPTool]:
        tools = []
        for _name, tool in self._mcp._tool_manager._tools.items():
            # tool.description is the full docstring; first line for brevity
            first_line = (tool.description or "").split("\n")[0].strip()
            tools.append(MCPTool(
                name=tool.name,
                description=first_line,
                input_schema=tool.parameters,  # already a JSON-schema dict
            ))
        return tools

    def call_tool(self, name: str, args: dict[str, Any] | None) -> Any:
        tool = self._mcp._tool_manager._tools.get(name)
        if tool is None:
            raise KeyError(f"Tool {name!r} not found")

        safe_args: dict[str, Any] = args or {}
        # Same context MCPServer.call_tool builds when no request is in flight.
        context = Context(mcp_server=self._mcp, subscriptions=self._mcp._subscriptions)
        coro = tool.run(safe_args, context)

        try:
            # If there's already a running event loop (FastAPI / SSE route), we
            # must NOT call asyncio.run() — it raises "cannot run nested loop".
            # Instead, dispatch to a worker thread that owns its own fresh loop.
            asyncio.get_running_loop()
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(asyncio.run, coro).result()
        except RuntimeError:
            # No running event loop (CLI path) — asyncio.run is safe.
            result = asyncio.run(coro)

        if isinstance(result, (dict, list)):
            return json.dumps(result, default=str)
        return str(result) if result is not None else ""
