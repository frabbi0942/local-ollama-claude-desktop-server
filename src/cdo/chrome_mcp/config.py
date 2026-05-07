"""Configuration for cdo-chrome-mcp. Reads env vars set by Claude Desktop's
MCP launcher (or by the LaunchAgent .plist if running in SSE mode)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class ChromeConfig:
    """Connection settings for Chrome's DevTools Protocol endpoint.

    cdp_url: HTTP base for CDP REST endpoints (`/json/version`, `/json`,
        `/json/new`, `/json/close`). The websocket URLs for individual
        targets are returned by these REST endpoints.
    connect_timeout: max seconds to wait for HTTP requests + websocket
        upgrades to Chrome before failing the tool call.
    """

    cdp_url: str = "http://localhost:9222"
    connect_timeout: float = 5.0

    @classmethod
    def from_env(cls) -> "ChromeConfig":
        return cls(
            cdp_url=os.environ.get("CDO_CHROME_MCP_CDP_URL", cls.cdp_url),
            connect_timeout=float(os.environ.get(
                "CDO_CHROME_MCP_CONNECT_TIMEOUT", cls.connect_timeout)),
        )
