"""MCP server entry. FastMCP-based; tools are defined in tools.py.

Mirrors src/cdo/web_mcp/server.py and src/cdo/chrome_mcp/server.py:
same dual-transport pattern (stdio default, SSE when
CDO_MAC_MCP_TRANSPORT=sse).
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from cdo.mac_mcp.config import MacConfig

mcp = FastMCP("cdo-mac")
config = MacConfig.from_env()
# NOTE: config.danger_mode is parsed but not yet consulted — no
# danger-mode tools are registered. See MacConfig docstring.


def run() -> None:
    """Run the MCP server. stdio by default; SSE when
    CDO_MAC_MCP_TRANSPORT=sse (used by the LaunchAgent)."""
    import os

    # Import tools for side effects so they register with `mcp`.
    from cdo.mac_mcp import tools  # noqa: F401

    transport = os.environ.get("CDO_MAC_MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run()
    elif transport == "sse":
        port = int(os.environ.get("CDO_MAC_MCP_PORT", "9380"))
        mcp.settings.host = os.environ.get("CDO_MAC_MCP_HOST", "127.0.0.1")
        mcp.settings.port = port
        mcp.run(transport="sse")
    else:
        raise ValueError(
            f"unknown CDO_MAC_MCP_TRANSPORT: {transport!r} "
            f"(expected 'stdio' or 'sse')"
        )
