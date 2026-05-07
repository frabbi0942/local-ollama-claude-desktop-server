"""MCP server entry. FastMCP-based; tools are defined in tools.py.

Mirrors src/cdo/web_mcp/server.py — same dual-transport pattern (stdio
default, SSE when CDO_CHROME_MCP_TRANSPORT=sse), same module-level
client + mcp instance that tools.py decorates.
"""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from cdo.chrome_mcp.config import ChromeConfig
from cdo.chrome_mcp.cdp_client import CdpClient

mcp = FastMCP("cdo-chrome")
_config = ChromeConfig.from_env()
client = CdpClient(_config)


def run() -> None:
    """Run the MCP server. stdio by default; SSE when
    CDO_CHROME_MCP_TRANSPORT=sse (used by the LaunchAgent)."""
    import os

    # Import tools for side effects so they register with `mcp`.
    from cdo.chrome_mcp import tools  # noqa: F401

    transport = os.environ.get("CDO_CHROME_MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run()
    elif transport == "sse":
        port = int(os.environ.get("CDO_CHROME_MCP_PORT", "9379"))
        mcp.settings.host = os.environ.get(
            "CDO_CHROME_MCP_HOST", "127.0.0.1")
        mcp.settings.port = port
        mcp.run(transport="sse")
    else:
        raise ValueError(
            f"unknown CDO_CHROME_MCP_TRANSPORT: {transport!r} "
            f"(expected 'stdio' or 'sse')"
        )
