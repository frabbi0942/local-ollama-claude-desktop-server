"""Safe-mode macOS automation tools.

Rule: every tool here either reads-only OR has a fixed,
non-data-bearing effect (notification, app activation, URL open,
TTS). No tool takes a file path. No tool runs arbitrary AppleScript
or shell commands.

Tools that would require accepting code or file paths from the model
(mac_run_applescript, mac_send_keys, mac_close_app) are intentionally
excluded from safe mode and live behind CDO_MAC_MCP_DANGER_MODE in
a future task.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from cdo.mac_mcp.runner import run_subprocess
from cdo.mac_mcp.server import mcp


def _is_private_or_loopback(host: str) -> bool:
    """Return True if host is loopback / link-local / RFC1918 / unspecified.

    Handles both DNS names ("localhost") and string-form IPv4/IPv6
    addresses. Falls back to False (public) for DNS names that aren't
    in the explicit deny-list.
    """
    if not host:
        return True
    h = host.lower().strip("[]")
    if h in ("localhost",):
        return True
    try:
        addr = ipaddress.ip_address(h)
    except ValueError:
        # Not an IP literal — DNS name not on the deny-list, treat as public.
        return False
    return (
        addr.is_loopback
        or addr.is_link_local
        or addr.is_private
        or addr.is_unspecified
    )


def _applescript_escape(s: str) -> str:
    """Escape a string for safe interpolation into an AppleScript literal.

    AppleScript strings are double-quoted; escape backslashes first,
    then double quotes. Newlines and carriage returns are stripped
    entirely — they're never legitimate in our one-liner scripts and
    leaving them in is a brittle dependency on AS string-parsing
    semantics.
    """
    s = s.replace("\r", "").replace("\n", "")
    return s.replace("\\", "\\\\").replace('"', '\\"')


@mcp.tool()
async def mac_clipboard_read() -> str:
    """Return the current clipboard text content (UTF-8, may be empty)."""
    try:
        return run_subprocess(["pbpaste"])
    except RuntimeError as e:
        return f"clipboard read failed: {e}"


@mcp.tool()
async def mac_clipboard_write(text: str) -> str:
    """Write `text` to the clipboard, replacing its current content.

    Returns a confirmation with the byte length written."""
    try:
        run_subprocess(["pbcopy"], input_text=text)
        return f"wrote {len(text)} chars to clipboard"
    except RuntimeError as e:
        return f"clipboard write failed: {e}"


@mcp.tool()
async def mac_notification(
    title: str, message: str, subtitle: str | None = None,
) -> str:
    """Display a macOS Notification Center banner.

    Args:
        title: Notification title (top line).
        message: Body text.
        subtitle: Optional subtitle (between title and body).
    """
    safe_title = _applescript_escape(title)
    safe_message = _applescript_escape(message)
    if subtitle is not None:
        safe_subtitle = _applescript_escape(subtitle)
        script = (
            f'display notification "{safe_message}" '
            f'with title "{safe_title}" subtitle "{safe_subtitle}"'
        )
    else:
        script = (
            f'display notification "{safe_message}" '
            f'with title "{safe_title}"'
        )
    try:
        run_subprocess(["osascript", "-e", script])
        return "notification posted"
    except RuntimeError as e:
        return f"notification failed: {e}"


@mcp.tool()
async def mac_open_app(app_name: str) -> str:
    """Open or focus a macOS application by name (e.g. 'Safari', 'Finder').

    Equivalent to clicking the app's Dock icon. Does not pass any
    arguments to the app — it just activates it.
    """
    safe = _applescript_escape(app_name)
    script = f'tell application "{safe}" to activate'
    try:
        run_subprocess(["osascript", "-e", script])
        return f"activated {app_name}"
    except RuntimeError as e:
        return f"open_app failed: {e}"


@mcp.tool()
async def mac_open_url(url: str) -> str:
    """Launch a URL in the user's default browser. CANNOT read the page.

    USE THIS ONLY when the user EXPLICITLY wants a URL launched in their
    browser without needing the page contents back — e.g. "open my
    GitHub notifications", "open this video for me to watch".

    DO NOT USE FOR:
      - "look up <X> on <site>" / "find <X> on the web"
      - "what does <site> say about <X>"
      - any task where you need to READ the page — use `chrome_navigate`
        for that (returns rendered DOM) or `web_search` for searches.

    `mac_open_url` returns immediately after launching — it has no way
    to capture what's on the page, no DOM, no text, no screenshot.

    Only http(s) URLs against public hosts are accepted. Loopback
    (127.0.0.0/8, ::1), link-local (169.254.0.0/16), RFC1918 private
    ranges (10/8, 172.16/12, 192.168/16), and unspecified (0.0.0.0)
    are rejected to prevent prompt-injected access to local services.
    """
    if not (url.startswith("http://") or url.startswith("https://")):
        return f"url scheme rejected (only http/https allowed): {url}"
    try:
        parsed = urlparse(url)
    except Exception as e:
        return f"url parse failed: {e}"
    if _is_private_or_loopback(parsed.hostname or ""):
        return f"url rejected: private/loopback/link-local host not allowed: {url}"
    try:
        run_subprocess(["open", url])
        return f"opened {url}"
    except RuntimeError as e:
        return f"open_url failed: {e}"


@mcp.tool()
async def mac_list_running_apps() -> str:
    """Return a comma-separated list of currently running app names.

    Filtered to user-facing apps (background-only processes excluded).
    """
    script = (
        'tell application "System Events" to get name of every '
        'process where background only is false'
    )
    try:
        return run_subprocess(["osascript", "-e", script])
    except RuntimeError as e:
        return f"list_running_apps failed: {e}"


@mcp.tool()
async def mac_get_frontmost_app() -> str:
    """Return the name of the currently focused (frontmost) application."""
    script = (
        'tell application "System Events" to get name of '
        'first application process whose frontmost is true'
    )
    try:
        return run_subprocess(["osascript", "-e", script])
    except RuntimeError as e:
        return f"get_frontmost_app failed: {e}"


@mcp.tool()
async def mac_say(text: str, voice: str | None = None) -> str:
    """Speak text aloud through the system default audio output.

    Args:
        text: What to say (sent as a single argv element to `say` —
            no shell, no escaping needed).
        voice: Optional voice name (e.g. "Samantha", "Alex"). Run
            `say -v ?` in Terminal for the full list.
    """
    argv = ["say"]
    if voice:
        argv += ["-v", voice]
    argv.append(text)
    try:
        run_subprocess(argv, timeout=60.0)  # speech can take many seconds
        return "spoken"
    except RuntimeError as e:
        return f"say failed: {e}"


@mcp.tool()
async def mac_battery_status() -> str:
    """Return raw `pmset -g batt` output.

    Battery percentage, AC state, estimated remaining time. Caller is
    expected to parse the human-readable output (it's stable enough
    across macOS versions for the model to read).
    """
    try:
        return run_subprocess(["pmset", "-g", "batt"])
    except RuntimeError as e:
        return f"battery_status failed: {e}"


@mcp.tool()
async def mac_screen_info() -> str:
    """Return macOS display configuration (resolution, displays, etc.).

    Sourced from `system_profiler SPDisplaysDataType` — slow but
    authoritative. Timeout is 30s to allow for the GPU enumeration
    that system_profiler does on first call.
    """
    try:
        return run_subprocess(
            ["system_profiler", "SPDisplaysDataType"], timeout=30.0)
    except RuntimeError as e:
        return f"screen_info failed: {e}"
