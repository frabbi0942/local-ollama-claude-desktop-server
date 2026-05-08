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
from cdo.chrome_mcp.url_match import tabs_match


def _connection_error(detail: object) -> str:
    return (
        f"Chrome is not reachable at {client._cfg.cdp_url}: {detail}. "
        f"Start Chrome with `--remote-debugging-port=9222` "
        f"(or set CDO_CHROME_MCP_CDP_URL to a different port)."
    )


async def _find_or_create_tab(url: str) -> dict:
    """Return an existing tab pointing at `url`, or create a new one.

    Why: the model often makes multiple calls against the same page —
    `chrome_navigate(url)` to read DOM, then `chrome_evaluate(url, ...)`
    to extract specific data. Without reuse, each call opens a new tab,
    leaving the user with N copies of the same page in their browser.

    Match is via `tabs_match` (see url_match.py): scheme + hostname +
    port + path must agree, query is enforced only if the model passed
    one, fragment is ignored, hostname is case-insensitive. This
    handles the dominant real-world failure mode — SPAs that push
    `?param=...` onto the URL after load via history.pushState —
    without conflating intentionally distinct query states.

    If list_tabs fails for any reason, fall through to new_tab so a
    transient CDP hiccup doesn't break tool calls.
    """
    try:
        tabs = await client.list_tabs()
        for t in tabs:
            if "webSocketDebuggerUrl" in t and tabs_match(url, t.get("url", "")):
                return t
    except Exception:
        pass
    return await client.new_tab(url)


@mcp.tool()
async def chrome_navigate(url: str) -> str:
    """Open a webpage in the user's Chrome and return its visible text.

    USE THIS FOR:
      - "look up <topic>" / "what does <site> say about <topic>"
      - "find today's <scores/news/prices/headlines> on <site>"
      - "open <site> in chrome" (and tell me what's on it)
      - reading the live state of a page (after JavaScript runs)

    PREFER THIS over `mac_open_url` when you need the page content —
    `mac_open_url` only launches a URL with no way to read it back.
    PREFER THIS over plain HTTP fetching when the site is a JS SPA
    (React/Vue/etc.) — plain HTTP returns the bootstrap HTML, not
    what the user actually sees.

    Returns the page's RENDERED TEXT (`document.body.innerText`),
    not the full HTML. Heavy sites like CNN can have 5+ MB of HTML
    (>1M tokens, far too big for local model context); the text
    content is typically 30-200 KB and is what a human would actually
    read. For full HTML use `chrome_get_html`. For specific elements
    or structured extraction use `chrome_evaluate(url, expression)`.

    The tab opens in the user's Chrome and **stays open**. Subsequent
    calls for the SAME URL reuse the existing tab. Use
    `chrome_list_tabs` + `chrome_close_tab` for cleanup.

    Args:
        url: Full URL (http:// or https://).

    Returns:
        The page's visible text, or a string error message if Chrome
        isn't reachable.
    """
    try:
        tab = await _find_or_create_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        return await client.get_text(tab["webSocketDebuggerUrl"])
    except Exception as e:
        return f"chrome_navigate failed: {e}"
    # Tab is intentionally left open — the user wants to see the page they
    # asked us to open. For cleanup use chrome_close_tab(tab_id).


@mcp.tool()
async def chrome_get_html(url: str) -> str:
    """Return the FULL outerHTML of a page (heavy — use sparingly).

    WARNING: heavy sites (CNN, ESPN, etc.) can return 5+ MB of HTML
    which is >1M tokens — likely to overflow local model context.
    For most tasks (reading content, finding info), prefer
    `chrome_navigate(url)` which returns just the visible text.

    Use this only when the structural markup matters: scraping with
    selectors, debugging page structure, finding hidden form fields,
    reading <meta> tags, etc.

    The tab opens (or is reused if already open) and stays open.
    """
    try:
        tab = await _find_or_create_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        return await client.get_dom(tab["webSocketDebuggerUrl"])
    except Exception as e:
        return f"chrome_get_html failed: {e}"


@mcp.tool()
async def chrome_screenshot(url: str) -> str:
    """Take a screenshot of a webpage as the user's Chrome renders it.

    USE THIS FOR:
      - "show me what <site> looks like"
      - capturing visual state (charts, layouts, complex pages where
        DOM text isn't enough)
      - debugging visual rendering issues

    The screenshot reflects the user's real Chrome (their fonts, their
    extensions if any, their logged-in state). If a tab is already open
    at this URL it is REUSED; otherwise a new tab opens. The tab
    **stays open** so the user can see and interact with the page.
    Returns a data URL (data:image/png;base64,...).
    """
    try:
        tab = await _find_or_create_tab(url)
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

    If a tab is already open at this URL it is REUSED — running multiple
    `chrome_evaluate` calls against the same URL will all hit the same
    tab, not open new ones. Use chrome_close_tab(tab_id) for cleanup.

    Args:
        url: Full URL to load before evaluating (or the URL of an
            already-open tab, in which case the existing tab is reused).
        expression: JavaScript expression evaluated in the page's main
            context (e.g. `document.title`, `[...document.querySelectorAll('h1')].map(h=>h.textContent)`).
    """
    try:
        tab = await _find_or_create_tab(url)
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
