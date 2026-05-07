"""MCP server entry. FastMCP-based; tools are defined in tools.py
(imported for side effects: each @mcp.tool() decorator registers
itself with the `mcp` instance defined here)."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from cdo.web_mcp.config import CamofoxConfig
from cdo.web_mcp.camofox_client import CamofoxClient

# Module-level instance — tools.py imports `mcp` from here and decorates
# functions on it. This pattern is required by FastMCP's design.
mcp = FastMCP("cdo-web")

# Shared client. CamofoxConfig.from_env() reads CAMOFOX_URL, CAMOFOX_API_KEY
# etc. set by Claude Desktop's MCP launcher.
_config = CamofoxConfig.from_env()
client = CamofoxClient(_config)


def run() -> None:
    """Run the MCP server. Transport defaults to stdio (Claude Desktop's
    MCP host launches us via stdin/stdout). Set CDO_WEB_MCP_TRANSPORT=sse
    and CDO_WEB_MCP_PORT to run as an SSE-over-HTTP server instead, which
    is what Claude Desktop's `managedMcpServers` enterprise-config field
    expects.
    """
    import os
    # Import tools for side effects so they register with `mcp`.
    from cdo.web_mcp import tools  # noqa: F401

    transport = os.environ.get("CDO_WEB_MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run()
    elif transport == "sse":
        port = int(os.environ.get("CDO_WEB_MCP_PORT", "9378"))
        # FastMCP's settings include host/port for SSE transport.
        mcp.settings.host = os.environ.get("CDO_WEB_MCP_HOST", "127.0.0.1")
        mcp.settings.port = port
        mcp.run(transport="sse")
    else:
        raise ValueError(
            f"unknown CDO_WEB_MCP_TRANSPORT: {transport!r} "
            f"(expected 'stdio' or 'sse')"
        )
