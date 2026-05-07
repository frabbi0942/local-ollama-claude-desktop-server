"""MacConfig: reads runtime config from env vars.

danger_mode: when False (the default), only the fixed allowlist of safe
tools is registered with the MCP server. When True, additional tools
like `mac_run_applescript` and `mac_send_keys` are exposed. Future:
gate via this single switch only — don't sprinkle env vars per tool.
"""

from __future__ import annotations

import os

from pydantic import BaseModel


class MacConfig(BaseModel):
    """Settings for cdo-mac-mcp.

    Defaults are conservative (safe mode). Overrides come via env var:
      - CDO_MAC_MCP_DANGER_MODE   ("1", "true", "yes" → True; else False)

    NOTE: danger_mode is currently parsed but NOT consulted by the server
    — there are no danger-mode tools registered yet. The flag exists so
    the env var contract is stable; future additions like
    `mac_run_applescript` will read this. Setting CDO_MAC_MCP_DANGER_MODE=1
    today does nothing.
    """

    danger_mode: bool = False

    @classmethod
    def from_env(cls) -> "MacConfig":
        raw = os.environ.get("CDO_MAC_MCP_DANGER_MODE", "0").strip().lower()
        return cls(danger_mode=raw in ("1", "true", "yes"))
