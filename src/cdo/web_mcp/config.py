"""CamofoxConfig: reads runtime config from env vars."""

from __future__ import annotations

import os

from pydantic import BaseModel


class CamofoxConfig(BaseModel):
    """Settings for the camofox HTTP client.

    Defaults are local-dev sensible. Overrides come via env vars set by
    Claude Desktop's MCP launcher (configured in mcp.json):
      - CAMOFOX_URL
      - CAMOFOX_USER_ID
      - CAMOFOX_API_KEY        (Bearer token, optional)
      - CAMOFOX_TIMEOUT        (seconds, default 30)
    """
    base_url: str = "http://localhost:9377"
    user_id: str = "cdo-web-mcp"
    api_key: str | None = None
    request_timeout: int = 30

    @classmethod
    def from_env(cls) -> "CamofoxConfig":
        return cls(
            base_url=os.environ.get("CAMOFOX_URL", "http://localhost:9377"),
            user_id=os.environ.get("CAMOFOX_USER_ID", "cdo-web-mcp"),
            api_key=os.environ.get("CAMOFOX_API_KEY"),
            request_timeout=int(os.environ.get("CAMOFOX_TIMEOUT", "30")),
        )
