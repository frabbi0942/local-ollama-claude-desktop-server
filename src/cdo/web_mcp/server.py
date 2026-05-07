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
    """Run the MCP server over stdio (the MCP spec's default transport)."""
    # Import tools for side effects so they register with `mcp`.
    from cdo.web_mcp import tools  # noqa: F401  (registration side-effect)

    mcp.run()
