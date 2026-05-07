"""Chrome DevTools Protocol client.

Talks to Chrome's `--remote-debugging-port` HTTP+WebSocket interface.
This module covers the REST endpoints (target discovery, creation,
closure). Per-target websocket commands are added in a follow-up
task (Task A3 / A4).

Stateless across calls — each method opens its own httpx client.
"""

from __future__ import annotations

import json
import re
from urllib.parse import quote

import httpx
import websockets

from cdo.chrome_mcp.config import ChromeConfig


class CdpError(RuntimeError):
    """Raised when Chrome's DevTools endpoint returns an unexpected
    status or is unreachable."""


# Chrome target IDs are 32-hex but we accept any non-path-bearing
# identifier — letters, digits, hyphens, underscores.
_TAB_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class CdpClient:
    """Async client for Chrome's DevTools Protocol REST API."""

    def __init__(self, cfg: ChromeConfig):
        self._cfg = cfg

    async def list_tabs(self) -> list[dict]:
        """Return all open page-type targets. Filters out iframes,
        service workers, background pages, etc. — the model only
        cares about user-visible tabs."""
        async with httpx.AsyncClient(timeout=self._cfg.connect_timeout) as http:
            r = await http.get(f"{self._cfg.cdp_url}/json")
            try:
                r.raise_for_status()
            except httpx.HTTPStatusError as e:
                raise CdpError(f"list_tabs failed: {e}") from e
            data = r.json()
        return [t for t in data if t.get("type") == "page"]

    async def new_tab(self, url: str) -> dict:
        """Open a new tab pointed at `url`. Returns the new target
        dict (id, webSocketDebuggerUrl, etc.)."""
        # Chrome's /json/new takes the destination URL as a raw query
        # string. quote() with safe chars covers most URLs; keeping
        # `:/?&=` unescaped matches Chrome's own examples.
        encoded = quote(url, safe=":/?&=")
        async with httpx.AsyncClient(timeout=self._cfg.connect_timeout) as http:
            r = await http.put(f"{self._cfg.cdp_url}/json/new?{encoded}")
            try:
                r.raise_for_status()
            except httpx.HTTPStatusError as e:
                raise CdpError(f"new_tab({url!r}) failed: {e}") from e
            return r.json()

    async def close_tab(self, tab_id: str) -> None:
        """Close a tab by id. Idempotent: a 404 (already closed) is
        treated as success. Raises on 5xx or other unexpected status."""
        if not _TAB_ID_RE.match(tab_id):
            raise CdpError(f"invalid tab_id: {tab_id!r}")
        async with httpx.AsyncClient(timeout=self._cfg.connect_timeout) as http:
            r = await http.get(f"{self._cfg.cdp_url}/json/close/{tab_id}")
            if r.status_code in (200, 404):
                return
            try:
                r.raise_for_status()
            except httpx.HTTPStatusError as e:
                raise CdpError(f"close_tab({tab_id!r}) failed: {e}") from e

    async def send_command(
        self, ws_url: str, method: str, params: dict | None = None,
    ) -> dict:
        """Open a websocket to a CDP target, send one method call,
        return its `result` field.

        CDP wire format:
          - client → server:  {id: int, method: str, params: dict}
          - server → client:  {id: int, result: dict}  on success
                          OR  {id: int, error: {code, message}}  on failure
                          OR  {method, params}  for unrelated events

        We use a fixed id=1 since each call opens a fresh socket. Events
        without a matching id are skipped. If the socket closes without
        a response, CdpError is raised.
        """
        params = params or {}
        async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
            await ws.send(json.dumps(
                {"id": 1, "method": method, "params": params}))
            async for raw in ws:
                msg = json.loads(raw)
                if msg.get("id") != 1:
                    continue
                if "error" in msg:
                    err = msg["error"]
                    raise CdpError(
                        f"CDP {method} failed: "
                        f"{err.get('message', err)} (code={err.get('code')})")
                return msg.get("result", {})
        raise CdpError(
            f"CDP socket closed before response to {method}")
