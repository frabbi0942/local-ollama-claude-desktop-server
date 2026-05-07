from unittest.mock import patch

import pytest


# Tools call into a module-level run_subprocess imported from
# cdo.mac_mcp.tools.run_subprocess. We patch THAT name so each test
# can inject behavior without spawning real subprocesses.


async def test_mac_clipboard_read():
    with patch("cdo.mac_mcp.tools.run_subprocess",
               return_value="hello clipboard"):
        from cdo.mac_mcp.tools import mac_clipboard_read
        out = await mac_clipboard_read()
    assert out == "hello clipboard"


async def test_mac_clipboard_read_handles_failure():
    """If pbpaste fails (somehow), return a string error, don't raise."""
    with patch("cdo.mac_mcp.tools.run_subprocess",
               side_effect=RuntimeError("permission denied")):
        from cdo.mac_mcp.tools import mac_clipboard_read
        out = await mac_clipboard_read()
    assert "failed" in out.lower() or "permission denied" in out


async def test_mac_clipboard_write_passes_text_via_stdin():
    captured = {}
    def fake_run(argv, input_text=None, timeout=10.0):
        captured["argv"] = argv
        captured["input_text"] = input_text
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_clipboard_write
        out = await mac_clipboard_write("test text")
    assert captured["argv"] == ["pbcopy"]
    assert captured["input_text"] == "test text"
    # Should report success
    assert "9" in out or "wrote" in out.lower() or "ok" in out.lower()


async def test_mac_clipboard_write_handles_failure():
    with patch("cdo.mac_mcp.tools.run_subprocess",
               side_effect=RuntimeError("disk full")):
        from cdo.mac_mcp.tools import mac_clipboard_write
        out = await mac_clipboard_write("x")
    assert "failed" in out.lower() or "disk full" in out


async def test_mac_notification_uses_osascript():
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_notification
        await mac_notification("Title", "Body", subtitle="Sub")
    assert captured["argv"][0] == "osascript"
    assert captured["argv"][1] == "-e"
    script = captured["argv"][2]
    assert "display notification" in script
    assert '"Body"' in script
    assert '"Title"' in script
    assert '"Sub"' in script


async def test_mac_notification_no_subtitle():
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_notification
        await mac_notification("T", "M")
    script = captured["argv"][2]
    # No "subtitle" clause when not provided
    assert "subtitle" not in script


async def test_mac_notification_escapes_double_quotes():
    """Embedded double quotes must be escaped as \\\" so AppleScript
    doesn't terminate the string early (and pose an injection risk)."""
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_notification
        await mac_notification('Has "quotes"', "Body")
    script = captured["argv"][2]
    assert 'Has \\"quotes\\"' in script


async def test_mac_notification_escapes_backslashes():
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_notification
        await mac_notification("path\\to\\thing", "body")
    script = captured["argv"][2]
    # backslash must be escaped to \\
    assert "path\\\\to\\\\thing" in script


async def test_mac_open_app():
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_open_app
        out = await mac_open_app("Safari")
    assert captured["argv"][0] == "osascript"
    assert 'tell application "Safari" to activate' in captured["argv"][2]
    assert "Safari" in out


async def test_mac_open_url_rejects_file_scheme():
    from cdo.mac_mcp.tools import mac_open_url
    out = await mac_open_url("file:///etc/passwd")
    assert "rejected" in out.lower()


async def test_mac_open_url_rejects_ssh_scheme():
    from cdo.mac_mcp.tools import mac_open_url
    out = await mac_open_url("ssh://user@host")
    assert "rejected" in out.lower()


async def test_mac_open_url_accepts_https():
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_open_url
        out = await mac_open_url("https://example.com")
    assert captured["argv"] == ["open", "https://example.com"]
    assert "example.com" in out


async def test_mac_open_url_accepts_http():
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_open_url
        await mac_open_url("http://example.com/page")
    assert captured["argv"] == ["open", "http://example.com/page"]


async def test_mac_notification_strips_newlines_in_input():
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_notification
        await mac_notification("line1\nline2", "body")
    script = captured["argv"][2]
    # Newline must be gone — neither literal \n in the script nor an
    # escape sequence.
    assert "\n" not in script.replace("\\n", "")
    assert "line1line2" in script


async def test_mac_open_url_rejects_localhost():
    from cdo.mac_mcp.tools import mac_open_url
    out = await mac_open_url("http://localhost:11434/api/generate")
    assert "rejected" in out.lower()


async def test_mac_open_url_rejects_127_0_0_1():
    from cdo.mac_mcp.tools import mac_open_url
    out = await mac_open_url("http://127.0.0.1:8080")
    assert "rejected" in out.lower()


async def test_mac_open_url_rejects_127_x_y_z():
    """The whole 127.0.0.0/8 range is loopback."""
    from cdo.mac_mcp.tools import mac_open_url
    out = await mac_open_url("http://127.55.55.55/")
    assert "rejected" in out.lower()


async def test_mac_open_url_rejects_link_local_imds():
    from cdo.mac_mcp.tools import mac_open_url
    out = await mac_open_url("http://169.254.169.254/latest/meta-data/")
    assert "rejected" in out.lower()


async def test_mac_open_url_rejects_ipv6_loopback():
    from cdo.mac_mcp.tools import mac_open_url
    out = await mac_open_url("http://[::1]/")
    assert "rejected" in out.lower()


async def test_mac_open_url_still_accepts_public_https():
    """The hostname check must not break public URLs."""
    captured = {}
    def fake_run(argv, **kw):
        captured["argv"] = argv
        return ""
    with patch("cdo.mac_mcp.tools.run_subprocess", side_effect=fake_run):
        from cdo.mac_mcp.tools import mac_open_url
        out = await mac_open_url("https://example.com/path?q=1")
    assert captured["argv"] == ["open", "https://example.com/path?q=1"]
    assert "example.com" in out
