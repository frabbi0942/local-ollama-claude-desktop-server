"""MCP tool definitions. Each @mcp.tool() decorator registers a tool
that Claude Desktop will surface to the model.

Tools are added in subsequent tasks. This stub exists only so
`from cdo.web_mcp import tools` succeeds during server startup.
"""

from __future__ import annotations

from cdo.web_mcp.server import mcp  # noqa: F401  (will be used in later tasks)
