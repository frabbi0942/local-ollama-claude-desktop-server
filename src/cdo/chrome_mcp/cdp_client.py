"""Chrome DevTools Protocol client.

Talks to Chrome's `--remote-debugging-port` HTTP+WebSocket interface.
This module covers the REST endpoints (target discovery, creation,
closure). Per-target websocket commands are added in a follow-up
task (Task A3 / A4).

Stateless across calls — each method opens its own httpx client.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from urllib.parse import quote

import httpx
import websockets

from cdo.chrome_mcp.config import ChromeConfig


# Max DOM/screenshot/eval payload size we accept on a CDP socket.
# 10 MB fits typical full-page screenshots and large DOMs without
# truncation; large enough to not silently drop legitimate data,
# small enough to bound memory use per call.
_WS_MAX_SIZE = 10 * 1024 * 1024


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

        Wire format (CDP):
          - client → server:  {id, method, params}
          - server → client:  {id, result}    on success
                          OR  {id, error}     on failure
                          OR  {method, params}  for unrelated events
                                                 (no id — skipped)

        We use a fixed id=1 since each call opens a fresh socket. If
        Chrome doesn't reply within `ws_timeout` (config), CdpError is
        raised — without this, a crashed tab or hung renderer would
        block the caller indefinitely.
        """
        params = params or {}

        async def _do_call() -> dict:
            async with websockets.connect(
                ws_url, max_size=_WS_MAX_SIZE,
            ) as ws:
                await ws.send(json.dumps(
                    {"id": 1, "method": method, "params": params}))
                async for raw in ws:
                    try:
                        msg = json.loads(raw)
                    except json.JSONDecodeError as e:
                        raise CdpError(
                            f"CDP {method}: malformed frame: {e}") from e
                    if msg.get("id") != 1:
                        continue
                    if "error" in msg:
                        err = msg["error"]
                        raise CdpError(
                            f"CDP {method} failed: "
                            f"{err.get('message', err)} "
                            f"(code={err.get('code')})")
                    return msg.get("result", {})
            raise CdpError(
                f"CDP socket closed before response to {method}")

        try:
            return await asyncio.wait_for(
                _do_call(), timeout=self._cfg.ws_timeout)
        except asyncio.TimeoutError as e:
            raise CdpError(
                f"CDP {method} timed out after "
                f"{self._cfg.ws_timeout}s") from e

    async def _wait_for_load(
        self, ws_url: str, timeout: float = 15.0,
    ) -> None:
        """Block until the page has navigated AND rendered substantial
        content, or timeout.

        Three conditions, all must be true:
          1. `document.location.href !== "about:blank"` — navigation
             has actually started. Chrome's /json/new returns the tab
             handle BEFORE navigation begins, and the initial about:blank
             page reports readyState=complete; without this gate
             we'd return the blank tab's empty DOM.
          2. `document.readyState === "complete"` — the initial page
             load is done.
          3. `document.body.innerText.length > 100` — the body has
             actual rendered text. This is the SPA-hydration gate:
             frameworks like Next.js / Vue mount an empty React root
             at readyState=complete and only render content several
             hundred ms later. The 100-char threshold catches this
             without being so high that minimal pages fail it (a
             typical "Hello world" page has 100+ chars including
             whitespace). Pages that genuinely have <100 chars of
             text will hit the timeout and return whatever's there.

        Uses Runtime.evaluate (one-shot CDP command) so we don't need
        event-listening infrastructure. Polls every 200ms.

        Silently returns on timeout — content capture proceeds with
        whatever the page state is. Better to return partial content
        than to surface a confusing CdpError.
        """
        check_expression = (
            "(document.location.href !== 'about:blank' && "
            "document.readyState === 'complete' && "
            "!!document.body && "
            "(document.body.innerText || '').length > 100)"
        )
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            ready = await self.evaluate(ws_url, check_expression)
            if ready is True:
                return
            await asyncio.sleep(0.2)

    async def get_text(self, ws_url: str) -> str:
        """Return the page's visible text content (body.innerText).

        This is what a user would see if they copy-pasted the page body —
        no scripts, no style tags, no comment nodes, no aria attribute
        noise. Typical sizes: 30-200 KB for content sites. Compare to
        `get_dom` which returns the full outerHTML and can easily be
        5+ MB on heavy sites like CNN — too big for many local models'
        context windows.

        Use this for "what's on the page" / "read me the headline" /
        "find today's scores" tasks. Use `get_dom` only when the
        full HTML structure matters (debugging, scraping with structure).
        """
        await self._wait_for_load(ws_url)
        text = await self.evaluate(ws_url, "document.body.innerText")
        if text is None:
            raise CdpError(
                "Runtime.evaluate(document.body.innerText) returned null "
                "— page may not have a body yet")
        if not isinstance(text, str):
            raise CdpError(
                f"Runtime.evaluate(body.innerText) returned non-string: "
                f"{type(text).__name__}")
        return text

    async def get_dom(self, ws_url: str) -> str:
        """Return the page's full outerHTML as a string.

        WARNING: heavy pages (CNN, ESPN, news sites) routinely produce
        5+ MB of HTML which translates to >1M tokens for local models —
        too big for typical context windows. Prefer `get_text` for
        "what's on the page" tasks. Use this only when the structural
        markup matters.

        Implementation note: we use Runtime.evaluate to read
        `document.documentElement.outerHTML` in one round-trip rather
        than the natural CDP sequence (DOM.getDocument → root nodeId →
        DOM.getOuterHTML). The reason is that CDP nodeIds are
        per-WebSocket-session, but our `send_command` opens a fresh
        socket per call — so a nodeId from one call is invalid in the
        next. Runtime.evaluate has no such session-bound state: the JS
        result is serialized eagerly and returned by value.
        """
        await self._wait_for_load(ws_url)
        html = await self.evaluate(
            ws_url, "document.documentElement.outerHTML")
        if html is None:
            raise CdpError(
                "Runtime.evaluate(document.documentElement.outerHTML) "
                "returned null — page may not have a DOM yet")
        if not isinstance(html, str):
            raise CdpError(
                f"Runtime.evaluate returned non-string DOM: "
                f"{type(html).__name__}")
        return html

    async def screenshot(self, ws_url: str) -> bytes:
        """Capture the current viewport as a PNG, return raw bytes."""
        await self._wait_for_load(ws_url)
        result = await self.send_command(ws_url, "Page.captureScreenshot")
        data = result.get("data")
        if data is None:
            raise CdpError(
                f"Page.captureScreenshot response missing data: {result!r}")
        return base64.standard_b64decode(data)

    async def evaluate(self, ws_url: str, expression: str):
        """Evaluate `expression` in the page's main JS context.

        Uses returnByValue=true so primitives, plain objects, and arrays
        come back as JSON-deserialized Python values. Functions, DOM
        nodes, and other non-serializable values return None (their
        `result.value` is absent).

        NOTE: evaluate must NOT call _wait_for_load — it would recurse
        infinitely (since _wait_for_load uses evaluate). The model can
        call chrome_evaluate explicitly with their own load checks.
        """
        result = await self.send_command(
            ws_url, "Runtime.evaluate",
            {"expression": expression, "returnByValue": True})
        return result.get("result", {}).get("value")
