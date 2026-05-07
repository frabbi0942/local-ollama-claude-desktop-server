"""MCP tool definitions. Each @mcp.tool() decorator registers a tool
that Claude Desktop will surface to the model."""

from __future__ import annotations

from urllib.parse import urlencode

from cdo.web_mcp.server import client, mcp


@mcp.tool()
async def web_search(query: str, max_results: int = 5) -> str:
    """Search the web. Returns the search engine's accessibility snapshot
    (titles, snippets, URLs). Useful for answering "what is X" / "latest
    news on Y" / "find a tutorial about Z" questions.

    Args:
        query: The search query (free-form text).
        max_results: Hint for how many results to return (informational —
            the snapshot includes whatever DuckDuckGo's first page shows).

    Returns:
        The page snapshot as text. The model is expected to parse it.
    """
    url = "https://html.duckduckgo.com/html/?" + urlencode({"q": query})
    try:
        tab_id = await client.open_tab(url)
    except Exception as e:
        return (
            f"web_search unable to reach camofox-browser at "
            f"{client._cfg.base_url}: {e}. Make sure camofox is running "
            f"(`cd /path/to/camofox-browser && npm start`)."
        )
    try:
        snapshot = await client.snapshot(tab_id)
        return f"Search results for: {query}\n\n{snapshot}"
    finally:
        await client.close_tab(tab_id)


@mcp.tool()
async def fetch_page(url: str) -> str:
    """Fetch a specific URL and return its accessibility snapshot.

    Use this when you have a known URL and want the page's structured
    content. For exploration / "find me information about X", prefer
    web_search.

    Args:
        url: The full URL to fetch (must be http:// or https://).
    Returns:
        The page snapshot as text.
    """
    try:
        tab_id = await client.open_tab(url)
    except Exception as e:
        return (
            f"fetch_page unable to reach camofox-browser at "
            f"{client._cfg.base_url}: {e}."
        )
    try:
        snapshot = await client.snapshot(tab_id)
        return f"Page: {url}\n\n{snapshot}"
    finally:
        await client.close_tab(tab_id)


@mcp.tool()
async def screenshot(url: str) -> str:
    """Take a screenshot of a page and return it as a base64 data URL.

    Useful when text extraction isn't enough (visual layouts, charts,
    complex pages). The model can include the data URL in a response
    so the user sees the image.

    Args:
        url: The full URL to screenshot.
    Returns:
        A data URL: `data:image/png;base64,<...>`.
    """
    import base64

    try:
        tab_id = await client.open_tab(url)
    except Exception as e:
        return f"screenshot failed: {e}"
    try:
        png = await client.screenshot(tab_id)
        b64 = base64.standard_b64encode(png).decode()
        return f"data:image/png;base64,{b64}"
    finally:
        await client.close_tab(tab_id)
