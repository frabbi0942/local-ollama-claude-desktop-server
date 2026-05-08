"""URL matching for Chrome tab reuse.

When the model calls chrome_navigate / get_html / screenshot / evaluate,
the chrome_mcp helper looks for an already-open tab to reuse instead of
spawning a duplicate. The naive `==` comparison breaks for modern web
apps because:

  - SPAs (Higgsfield, Linear, Notion, ChatGPT, Claude.ai) push state
    onto the URL via history.pushState after load — the live tab URL
    drifts from the URL the model originally passed.
  - Hostnames are case-insensitive (RFC 3986 §3.2.2).
  - A trailing slash on the path doesn't change the resource
    (RFC 3986 §6.2.2.3).
  - Fragments are client-side only and don't affect the loaded page.

`tabs_match` codifies a "model intent" comparison:

  scheme + hostname + port + path (trailing slash stripped) must agree.

  If the model passed a query, the tab's query must match exactly —
  '?q=A' and '?q=B' are different states, not the same page.

  If the model passed NO query, any query on the existing tab is
  accepted — that's the SPA-drift case.

  Fragments are always ignored.

This is intentionally not "origin + path only" matching: a model
visiting `/search?q=cats` should not hijack a tab open at
`/search?q=dogs`.
"""
from __future__ import annotations

from urllib.parse import urlparse


def tabs_match(passed: str, current: str) -> bool:
    """Return True if `current` is the tab the model meant by `passed`.

    See module docstring for the matching rules.
    """
    p = urlparse(passed)
    c = urlparse(current)

    if p.scheme.lower() != c.scheme.lower():
        return False
    if (p.hostname or "").lower() != (c.hostname or "").lower():
        return False
    if p.port != c.port:
        return False
    if p.path.rstrip("/") != c.path.rstrip("/"):
        return False
    # Query is "soft": only enforced when the model passed one.
    if p.query and p.query != c.query:
        return False
    return True
