"""cdo-chrome-mcp: MCP server bridging Chrome via DevTools Protocol."""

from __future__ import annotations


def main() -> None:
    """Console entry point. Imports and runs the MCP server."""
    from cdo.chrome_mcp.server import run

    run()


__all__ = ["main"]
