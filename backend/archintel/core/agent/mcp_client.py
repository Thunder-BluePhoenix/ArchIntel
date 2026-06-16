"""MCPClient — calls MCP tool functions (doc 31 §31.5).

In-process mode: calls archintel.mcp.tools.* functions directly — no subprocess,
no protocol overhead. External servers would use stdio/HTTP transport (future).
"""

from __future__ import annotations

import json
from typing import Any

from archintel.core.agent.types import MCPTool


class InProcessMCPClient:
    """Calls ArchIntel MCP tool functions directly (no subprocess or HTTP hop)."""

    def __init__(self, mcp_app: Any) -> None:
        self._mcp = mcp_app

    def list_tools(self) -> list[MCPTool]:
        tools = []
        for name, fn in self._mcp._tool_manager._tools.items():
            # FastMCP stores tool metadata on the registered function
            desc = (fn.__doc__ or "").strip().split("\n")[0]
            schema = getattr(fn, "_mcp_schema", None) or {}
            tools.append(MCPTool(
                name=name,
                description=desc,
                input_schema=schema or {"type": "object", "properties": {}},
            ))
        return tools

    def call_tool(self, name: str, args: dict[str, Any]) -> Any:
        fn = self._mcp._tool_manager._tools.get(name)
        if fn is None:
            raise KeyError(f"Tool {name!r} not found")
        result = fn(**args)
        # Normalise to string for the LLM context window
        if isinstance(result, (dict, list)):
            return json.dumps(result, default=str)
        return str(result)
