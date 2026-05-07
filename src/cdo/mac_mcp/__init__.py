"""cdo-mac-mcp: MCP server for macOS automation via osascript (safe mode).

Run as a console entrypoint: `cdo-mac-mcp`.
"""

from __future__ import annotations


def main() -> None:
    """Console entry point. Imports and runs the MCP server."""
    from cdo.mac_mcp.server import run

    run()


__all__ = ["main"]
