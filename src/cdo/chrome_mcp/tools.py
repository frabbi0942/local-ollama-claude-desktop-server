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
    """Open URL in a new Chrome tab, return the rendered DOM (HTML), close.

    Use when you want page content reflecting JavaScript execution
    (SPAs, dynamic content). For static HTML, plain HTTP fetching is
    cheaper.

    Args:
        url: Full URL to navigate to (http:// or https://).

    Returns:
        The page's outerHTML, or an error message if Chrome isn't
        reachable.
    """
    try:
        tab = await client.new_tab(url)
    except Exception as e:
        return _connection_error(e)
    try:
        return await client.get_dom(tab["webSocketDebuggerUrl"])
    except Exception as e:
        return f"chrome_navigate failed: {e}"
    finally:
        try:
            await client.close_tab(tab["id"])
        except Exception:
            pass  # cleanup is best-effort; don't mask the original error


@mcp.tool()
async def chrome_get_dom(url: str) -> str:
    """Alias for chrome_navigate. Open URL, return rendered HTML, close."""
    return await chrome_navigate(url)


@mcp.tool()
async def chrome_screenshot(url: str) -> str:
    """Open URL in a new tab, capture a PNG screenshot, return as a
    data URL (data:image/png;base64,...). Tab is closed afterward.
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
    finally:
        try:
            await client.close_tab(tab["id"])
        except Exception:
            pass


@mcp.tool()
async def chrome_evaluate(url: str, expression: str) -> str:
    """Open URL, evaluate a JS expression in the page, return JSON result.

    The expression must return a JSON-serializable value. Functions,
    DOM nodes, and other non-serializable results return "null".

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
    finally:
        try:
            await client.close_tab(tab["id"])
        except Exception:
            pass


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
