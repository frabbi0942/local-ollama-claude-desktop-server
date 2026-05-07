"""Tests for `cdo install` registering all 3 MCP servers + 4 LaunchAgents.

Uses tmp_path-mocked installer paths so it doesn't touch the real filesystem.
"""
import json

from click.testing import CliRunner

from cdo.cli import main as cli
from cdo import installer


def _stub_side_effects(monkeypatch):
    """Bypass anything that would touch the real system."""
    monkeypatch.setattr(
        installer, "is_claude3p_bootstrapped", lambda *a, **k: True)
    monkeypatch.setattr(installer, "quit_claude_app", lambda: None)
    monkeypatch.setattr(installer, "open_claude_app", lambda *a, **k: None)
    monkeypatch.setattr(installer, "load_launch_agent", lambda *a: None)
    monkeypatch.setattr(installer, "load_web_mcp_launch_agent", lambda *a: None)
    monkeypatch.setattr(
        installer, "load_chrome_mcp_launch_agent", lambda *a: None)
    monkeypatch.setattr(installer, "load_mac_mcp_launch_agent", lambda *a: None)


def test_install_writes_three_managed_mcp_servers(tmp_path, monkeypatch):
    base_dir = tmp_path / "Claude-3p"
    la_dir = tmp_path / "LaunchAgents"
    _stub_side_effects(monkeypatch)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "install", "--no-launch",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
        "--cdo-exec", "/x/cdo",
    ])
    assert result.exit_code == 0, result.output

    cfg = json.loads(
        (base_dir / "configLibrary"
         / f"{installer._CONFIG_UUID}.json").read_text())
    names = [m["name"] for m in cfg["managedMcpServers"]]
    assert names == ["cdo-web", "cdo-chrome", "cdo-mac"]
    urls = {m["name"]: m["url"] for m in cfg["managedMcpServers"]}
    assert urls["cdo-web"]    == "http://127.0.0.1:9378/sse"
    assert urls["cdo-chrome"] == "http://127.0.0.1:9379/sse"
    assert urls["cdo-mac"]    == "http://127.0.0.1:9380/sse"
    transports = {m["name"]: m["transport"] for m in cfg["managedMcpServers"]}
    assert all(t == "sse" for t in transports.values())


def test_install_writes_all_four_launchagent_plists(tmp_path, monkeypatch):
    base_dir = tmp_path / "Claude-3p"
    la_dir = tmp_path / "LaunchAgents"
    _stub_side_effects(monkeypatch)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "install", "--no-launch",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
        "--cdo-exec", "/x/cdo",
    ])
    assert result.exit_code == 0, result.output

    assert (la_dir / "com.cdo.proxy.plist").exists()
    assert (la_dir / "com.cdo.web-mcp.plist").exists()
    assert (la_dir / "com.cdo.chrome-mcp.plist").exists()
    assert (la_dir / "com.cdo.mac-mcp.plist").exists()


def test_install_no_autostart_skips_launchagents(tmp_path, monkeypatch):
    base_dir = tmp_path / "Claude-3p"
    la_dir = tmp_path / "LaunchAgents"
    _stub_side_effects(monkeypatch)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "install", "--no-launch", "--no-autostart",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
        "--cdo-exec", "/x/cdo",
    ])
    assert result.exit_code == 0, result.output

    # Config still written but no plists
    cfg = json.loads(
        (base_dir / "configLibrary"
         / f"{installer._CONFIG_UUID}.json").read_text())
    assert len(cfg["managedMcpServers"]) == 3
    assert not (la_dir / "com.cdo.proxy.plist").exists()
    assert not (la_dir / "com.cdo.web-mcp.plist").exists()
    assert not (la_dir / "com.cdo.chrome-mcp.plist").exists()
    assert not (la_dir / "com.cdo.mac-mcp.plist").exists()
