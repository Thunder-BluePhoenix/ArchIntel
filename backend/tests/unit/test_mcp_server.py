"""The MCP server builds against the pinned mcp SDK and its tools are callable in-process."""

from __future__ import annotations

import asyncio
import json

from archintel.core.agent.mcp_client import InProcessMCPClient
from archintel.mcp import server


def test_server_registers_full_surface():
    async def surface():
        return (
            await server.mcp.list_tools(),
            await server.mcp.list_resources(),
            await server.mcp.list_resource_templates(),
            await server.mcp.list_prompts(),
        )

    tools, resources, templates, prompts = asyncio.run(surface())
    assert len(tools) == 12
    assert len(resources) + len(templates) == 6
    assert len(prompts) == 4
    assert "archintel_list_repos" in {t.name for t in tools}


def test_in_process_client_calls_a_tool(engine, monkeypatch):
    from archintel.mcp.tools import repos

    monkeypatch.setattr(repos, "get_engine", lambda: engine)
    client = InProcessMCPClient(server.mcp)
    assert "archintel_list_repos" in {t.name for t in client.list_tools()}
    assert json.loads(client.call_tool("archintel_list_repos", {})) == []
