"""Configuration for cdo-chrome-mcp. Reads env vars set by Claude Desktop's
MCP launcher (or by the LaunchAgent .plist if running in SSE mode)."""

from __future__ import annotations

import os

from pydantic import BaseModel


class ChromeConfig(BaseModel):
    """Connection settings for Chrome's DevTools Protocol endpoint.

    Defaults are local-dev sensible. Overrides come via env vars:
      - CDO_CHROME_MCP_CDP_URL          (default http://localhost:9222)
      - CDO_CHROME_MCP_CONNECT_TIMEOUT  (seconds, default 5)
      - CDO_CHROME_MCP_WS_TIMEOUT       (seconds, default 30)

    cdp_url: HTTP base for CDP REST endpoints (`/json/version`, `/json`,
        `/json/new`, `/json/close`). Per-target websocket URLs are
        returned by these REST endpoints.
    connect_timeout: max seconds to wait for HTTP requests + websocket
        upgrades to Chrome before failing the tool call.
    ws_timeout: max seconds to wait for a CDP command response on an
        open websocket before failing the tool call. Guards against
        hung renderers or crashed tabs that accept the socket but never
        reply.
    """

    cdp_url: str = "http://localhost:9222"
    connect_timeout: float = 5.0
    ws_timeout: float = 30.0

    @classmethod
    def from_env(cls) -> "ChromeConfig":
        return cls(
            cdp_url=os.environ.get("CDO_CHROME_MCP_CDP_URL",
                                   "http://localhost:9222"),
            connect_timeout=float(os.environ.get(
                "CDO_CHROME_MCP_CONNECT_TIMEOUT", "5.0")),
            ws_timeout=float(os.environ.get(
                "CDO_CHROME_MCP_WS_TIMEOUT", "30.0")),
        )
