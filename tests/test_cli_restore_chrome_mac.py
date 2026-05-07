"""Tests for `cdo restore` removing all 4 LaunchAgents (proxy + 3 MCP)."""
from click.testing import CliRunner

from cdo.cli import main as cli
from cdo import installer


def test_restore_removes_all_four_launchagents(tmp_path, monkeypatch):
    la_dir = tmp_path / "LaunchAgents"
    base_dir = tmp_path / "Claude-3p"
    la_dir.mkdir()
    # Pre-create plists so remove can delete them
    for name in (
        "com.cdo.proxy.plist",
        "com.cdo.web-mcp.plist",
        "com.cdo.chrome-mcp.plist",
        "com.cdo.mac-mcp.plist",
    ):
        (la_dir / name).write_text("<plist/>")

    monkeypatch.setattr(installer, "quit_claude_app", lambda: None)
    monkeypatch.setattr(installer, "open_claude_app", lambda *a, **k: None)
    for fn in (
        "unload_launch_agent",
        "unload_web_mcp_launch_agent",
        "unload_chrome_mcp_launch_agent",
        "unload_mac_mcp_launch_agent",
    ):
        monkeypatch.setattr(installer, fn, lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "restore",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
    ])
    assert result.exit_code == 0, result.output
    for name in (
        "com.cdo.proxy.plist",
        "com.cdo.web-mcp.plist",
        "com.cdo.chrome-mcp.plist",
        "com.cdo.mac-mcp.plist",
    ):
        assert not (la_dir / name).exists(), f"{name} should be removed"
