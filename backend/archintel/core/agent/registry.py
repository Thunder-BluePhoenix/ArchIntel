"""MCPRegistry — aggregates tools from all connected MCP clients (doc 31 §31.6)."""

from __future__ import annotations

from typing import Any

from archintel.core.agent.mcp_client import InProcessMCPClient
from archintel.core.agent.types import MCPTool


class MCPRegistry:
    """Manages a set of named MCP clients and aggregates their tool lists.

    Tool names are globally unique across servers. ArchIntel tools are prefixed
    archintel_; external server tools keep their own prefix.
    """

    def __init__(self) -> None:
        self._clients: dict[str, InProcessMCPClient] = {}
        self._tool_to_client: dict[str, str] = {}  # tool_name → client_name

    def register(self, name: str, client: InProcessMCPClient) -> None:
        self._clients[name] = client
        for tool in client.list_tools():
            self._tool_to_client[tool.name] = name

    def all_tools(self) -> list[MCPTool]:
        tools = []
        for client in self._clients.values():
            tools.extend(client.list_tools())
        return tools

    def call_tool(self, tool_name: str, args: dict[str, Any]) -> Any:
        client_name = self._tool_to_client.get(tool_name)
        if client_name is None:
            raise KeyError(f"No client registered for tool {tool_name!r}")
        return self._clients[client_name].call_tool(tool_name, args)


def build_default_registry() -> MCPRegistry:
    """Build the default registry wired to ArchIntel's own MCP server (in-process)."""
    from archintel.mcp.server import mcp as archintel_mcp

    registry = MCPRegistry()
    registry.register("archintel", InProcessMCPClient(archintel_mcp))
    return registry
