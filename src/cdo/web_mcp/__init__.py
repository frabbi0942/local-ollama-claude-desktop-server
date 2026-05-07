"""cdo-web-mcp: MCP server exposing camofox-browser as web tools.

Run as a console entrypoint: `cdo-web-mcp`. Claude Desktop launches it
via its MCP config. Communication is over stdio per the MCP spec.
"""

from __future__ import annotations


def main() -> None:
    """Console entry point. Imports and runs the MCP server."""
    from cdo.web_mcp.server import run

    run()
