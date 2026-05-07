"""MCP tool definitions for Chrome control.

Each @mcp.tool() decorator registers a tool with Claude Desktop.
Tools are stateless by default — chrome_navigate/get_dom/screenshot/
evaluate each open + use + close their own tab. chrome_open_tab and
chrome_close_tab provide an explicit pair for stateful workflows
(click → snapshot the same page).
"""

from __future__ import annotations

import base64
import json

from cdo.chrome_mcp.server import client, mcp


def _connection_error(detail: object) -> str:
    return (
        f"Chrome is not reachable at {client._cfg.cdp_url}: {detail}. "
        f"Start Chrome with `--remote-debugging-port=9222` "
        f"(or set CDO_CHROME_MCP_CDP_URL to a different port)."
    )


@mcp.tool()
async def chrome_navigate(url: str) -> str:
    """Open a webpage in the user's Chrome and return what's actually on it.

    USE THIS FOR:
      - "look up <topic>" / "what does <site> say about <topic>"
      - "find today's <scores/news/prices> on <site>"
      - "open <site> in chrome" (and tell me what's on it)
      - reading the live state of a page (after JavaScript runs)
      - inspecting what's rendered in the user's REAL browser

    PREFER THIS over `mac_open_url` when you need the page content —
    `mac_open_url` only launches a URL with no way to read what's there.
    PREFER THIS over plain HTTP fetching when the site is a JavaScript
    SPA (React/Vue/etc.) — plain HTTP returns the bootstrap HTML,
    not what the user actually sees.

    The tab opens in the user's Chrome (real cookies, real logged-in
    sessions, real fingerprint), waits for navigation + SPA hydration,
    and **stays open** so the user can see and interact with the page.
    Use `chrome_list_tabs` and `chrome_close_tab` to clean up later.

    Args:
        url: Full URL (http:// or https://).

    Returns:
        The page's outerHTML, or a string error message if Chrome isn't
        reachable on its DevTools port.
    """
    try:
        tab = await client.new_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        return await client.get_dom(tab["webSocketDebuggerUrl"])
    except Exception as e:
        return f"chrome_navigate failed: {e}"
    # Tab is intentionally left open — the user wants to see the page they
    # asked us to open. For cleanup use chrome_close_tab(tab_id) where
    # tab_id comes from chrome_list_tabs.


@mcp.tool()
async def chrome_screenshot(url: str) -> str:
    """Take a screenshot of a webpage as the user's Chrome renders it.

    USE THIS FOR:
      - "show me what <site> looks like"
      - capturing visual state (charts, layouts, complex pages where
        DOM text isn't enough)
      - debugging visual rendering issues

    The screenshot reflects the user's real Chrome (their fonts, their
    extensions if any, their logged-in state). The tab **stays open**
    so the user can see and interact with the page. Returns a data URL
    (data:image/png;base64,...).
    """
    try:
        tab = await client.new_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        png = await client.screenshot(tab["webSocketDebuggerUrl"])
        return f"data:image/png;base64,{base64.standard_b64encode(png).decode()}"
    except Exception as e:
        return f"chrome_screenshot failed: {e}"
    # Tab left open — see chrome_navigate.


@mcp.tool()
async def chrome_evaluate(url: str, expression: str) -> str:
    """Open URL, evaluate a JS expression in the page, return JSON result.

    The expression must return a JSON-serializable value. Functions,
    DOM nodes, and other non-serializable results return "null".

    The tab **stays open** so the user can see and interact with the
    page. Use chrome_close_tab(tab_id) for cleanup.

    Args:
        url: Full URL to load before evaluating.
        expression: JavaScript expression evaluated in the page's main
            context (e.g. `document.title`, `[...document.querySelectorAll('h1')].map(h=>h.textContent)`).
    """
    try:
        tab = await client.new_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        value = await client.evaluate(
            tab["webSocketDebuggerUrl"], expression)
        return json.dumps(value)
    except Exception as e:
        return f"chrome_evaluate failed: {e}"
    # Tab left open — see chrome_navigate.


@mcp.tool()
async def chrome_list_tabs() -> str:
    """List all open Chrome tabs as JSON [{id, url, title}, ...].

    Tabs without an "id" field (worker/browser targets that occasionally
    surface) are skipped rather than crashing the tool.
    """
    try:
        tabs = await client.list_tabs()
        return json.dumps([
            {"id": t["id"],
             "url": t.get("url", ""),
             "title": t.get("title", "")}
            for t in tabs
            if "id" in t
        ], indent=2)
    except Exception as e:
        return _connection_error(e)


@mcp.tool()
async def chrome_open_tab(url: str) -> str:
    """Open a persistent tab, return its tab_id (for stateful sessions).

    Pair with chrome_close_tab. For one-shot navigation prefer
    chrome_navigate which auto-closes.
    """
    try:
        tab = await client.new_tab(url)
        return tab["id"]
    except Exception as e:
        return _connection_error(e)


@mcp.tool()
async def chrome_close_tab(tab_id: str) -> str:
    """Close a previously-opened tab. Idempotent."""
    try:
        await client.close_tab(tab_id)
        return f"closed {tab_id}"
    except Exception as e:
        return f"chrome_close_tab failed at {client._cfg.cdp_url}: {e}"
