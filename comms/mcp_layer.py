"""
MCP layer — wraps each AgentPod as an MCP server so other agents
(or external MCP clients) can discover and call its capabilities.

Uses the official MCP Python SDK (mcp>=1.0.0).
Each agent gets its own MCPServer instance; they run independently.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

try:
    from mcp.server import Server
    from mcp.server.models import InitializationOptions
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent, CallToolResult
    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False

if TYPE_CHECKING:
    from core.agent_pod import AgentPod


class AgentMCPServer:
    """
    Wraps an AgentPod as an MCP server.

    In a full deployment you would run one process per agent and route stdio
    through a subprocess. For in-process use, call `register_with_registry`
    instead so other agents can call tools directly without stdio.
    """

    def __init__(self, agent_pod: "AgentPod"):
        if not MCP_AVAILABLE:
            raise ImportError(
                "mcp package not installed. Run: pip install mcp>=1.0.0"
            )
        self.agent = agent_pod
        self.server = Server(name=agent_pod.agent_id)
        self._register_handlers()

    def _register_handlers(self) -> None:
        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            return [
                Tool(
                    name=cap,
                    description=f"Agent {self.agent.agent_id}: execute '{cap}' capability",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "input": {
                                "type": "string",
                                "description": "Task input / prompt for this capability",
                            }
                        },
                        "required": ["input"],
                    },
                )
                for cap in self.agent.capabilities
            ]

        @self.server.call_tool()
        async def call_tool(name: str, arguments: dict) -> list[TextContent]:
            if name not in self.agent.capabilities:
                return [TextContent(type="text", text=f"Unknown capability: {name}")]
            try:
                result = await self.agent.execute_task(
                    {"capability": name, "input": arguments.get("input", "")}
                )
                return [TextContent(type="text", text=str(result))]
            except Exception as e:
                return [TextContent(type="text", text=f"Error: {e}")]

    async def run_stdio(self) -> None:
        """Run the MCP server over stdio (for subprocess-based deployments)."""
        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                InitializationOptions(
                    server_name=self.agent.agent_id,
                    server_version="0.1.0",
                    capabilities=self.server.get_capabilities(
                        notification_options=None,
                        experimental_capabilities=None,
                    ),
                ),
            )


class MCPRegistry:
    """
    In-process registry that maps capability names to AgentMCPServer instances.
    Allows agents to call each other's MCP tools without spawning subprocesses.
    """

    def __init__(self):
        self._servers: dict[str, AgentMCPServer] = {}

    def register(self, mcp_server: AgentMCPServer) -> None:
        self._servers[mcp_server.agent.agent_id] = mcp_server

    def unregister(self, agent_id: str) -> None:
        self._servers.pop(agent_id, None)

    def find_by_capability(self, capability: str) -> list[AgentMCPServer]:
        return [
            srv
            for srv in self._servers.values()
            if capability in srv.agent.capabilities
            and srv.agent.status == "running"
        ]

    async def call_tool(
        self, capability: str, input_text: str, agent_id: str = None
    ) -> str:
        """
        Call a tool by capability name. Optionally target a specific agent.
        Returns the first result or raises if no server found.
        """
        if agent_id:
            srv = self._servers.get(agent_id)
            if srv is None:
                raise KeyError(f"No MCP server registered for agent {agent_id}")
            servers = [srv]
        else:
            servers = self.find_by_capability(capability)
            if not servers:
                raise KeyError(f"No MCP server registered for capability '{capability}'")

        # pick healthiest
        srv = max(servers, key=lambda s: s.agent.health_score)
        result = await srv.agent.execute_task(
            {"capability": capability, "input": input_text}
        )
        return str(result)

    def list_capabilities(self) -> dict[str, list[str]]:
        """Return {agent_id: [capabilities]} for all registered servers."""
        return {
            agent_id: srv.agent.capabilities
            for agent_id, srv in self._servers.items()
        }
