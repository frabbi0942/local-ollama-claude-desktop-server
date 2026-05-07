"""Async HTTP client for camofox-browser."""

from __future__ import annotations

import httpx

from cdo.web_mcp.config import CamofoxConfig


class CamofoxError(RuntimeError):
    """Raised when camofox returns a non-2xx response or is unreachable."""


class CamofoxClient:
    """Async wrapper around camofox-browser's REST API.

    All methods that interact with tabs include the configured `userId`
    so camofox can route the request to the right session.
    """

    def __init__(self, cfg: CamofoxConfig) -> None:
        self._cfg = cfg
        self._timeout = httpx.Timeout(cfg.request_timeout, connect=5.0)

    def _headers(self) -> dict[str, str]:
        if self._cfg.api_key:
            return {"authorization": f"Bearer {self._cfg.api_key}"}
        return {}

    async def health(self) -> bool:
        """Best-effort liveness check. Returns False on any error."""
        try:
            async with httpx.AsyncClient(
                base_url=self._cfg.base_url, timeout=self._timeout
            ) as c:
                resp = await c.get("/health", headers=self._headers())
                return resp.status_code == 200 and resp.json().get("ok") is True
        except (httpx.TransportError, ValueError):
            return False

    async def open_tab(self, url: str) -> str:
        """Open a new tab pointing at `url`. Returns the tab id."""
        body = {"userId": self._cfg.user_id, "url": url}
        async with httpx.AsyncClient(
            base_url=self._cfg.base_url, timeout=self._timeout
        ) as c:
            resp = await c.post("/tabs/open", json=body, headers=self._headers())
        if resp.status_code >= 400:
            raise CamofoxError(
                f"open_tab failed: {resp.status_code} {resp.text[:200]}"
            )
        data = resp.json()
        tab_id = data.get("tabId") or data.get("id")
        if not tab_id:
            raise CamofoxError(
                f"open_tab: response missing tabId/id: {data}"
            )
        return tab_id

    async def snapshot(self, tab_id: str) -> str:
        """Get the accessibility-tree snapshot of the tab as text."""
        async with httpx.AsyncClient(
            base_url=self._cfg.base_url, timeout=self._timeout
        ) as c:
            resp = await c.get(
                f"/tabs/{tab_id}/snapshot",
                params={"userId": self._cfg.user_id},
                headers=self._headers(),
            )
        if resp.status_code >= 400:
            raise CamofoxError(
                f"snapshot failed: {resp.status_code} {resp.text[:200]}"
            )
        data = resp.json()
        # camofox may put the text under "snapshot" or "text"; tolerate both.
        return data.get("snapshot") or data.get("text") or str(data)

    async def screenshot(self, tab_id: str) -> bytes:
        """Get a PNG screenshot of the tab as raw bytes."""
        async with httpx.AsyncClient(
            base_url=self._cfg.base_url, timeout=self._timeout
        ) as c:
            resp = await c.get(
                f"/tabs/{tab_id}/screenshot",
                params={"userId": self._cfg.user_id},
                headers=self._headers(),
            )
        if resp.status_code >= 400:
            raise CamofoxError(
                f"screenshot failed: {resp.status_code} {resp.text[:200]}"
            )
        return resp.content

    async def close_tab(self, tab_id: str) -> None:
        """Close a tab. Best-effort: errors are swallowed so callers
        can use try/finally without losing the original exception."""
        try:
            async with httpx.AsyncClient(
                base_url=self._cfg.base_url, timeout=self._timeout
            ) as c:
                await c.delete(
                    f"/tabs/{tab_id}",
                    params={"userId": self._cfg.user_id},
                    headers=self._headers(),
                )
        except httpx.TransportError:
            pass  # camofox is down — caller has bigger problems
