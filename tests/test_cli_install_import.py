"""Tests for `cdo install` running the default-profile import step.

Verifies the install command:
  - Imports Claude Extensions + claude_desktop_config.json by default.
  - Skips when --no-import-default is passed.
  - Surfaces a summary line in stdout so the user knows what happened.
  - Honors --default-base-dir (test-only override; same pattern as
    --base-dir / --launch-agent-dir).
"""
import json
from pathlib import Path

from click.testing import CliRunner

from cdo.cli import main as cli
from cdo import installer


def _stub_side_effects(monkeypatch):
    monkeypatch.setattr(
        installer, "is_claude3p_bootstrapped", lambda *a, **k: True)
    monkeypatch.setattr(installer, "quit_claude_app", lambda: None)
    monkeypatch.setattr(installer, "open_claude_app", lambda *a, **k: None)
    monkeypatch.setattr(installer, "load_launch_agent", lambda *a: None)
    monkeypatch.setattr(installer, "load_web_mcp_launch_agent", lambda *a: None)
    monkeypatch.setattr(
        installer, "load_chrome_mcp_launch_agent", lambda *a: None)
    monkeypatch.setattr(installer, "load_mac_mcp_launch_agent", lambda *a: None)


def _populate_default_profile(base: Path) -> None:
    base.mkdir(parents=True, exist_ok=True)
    ext = base / "Claude Extensions" / "ant.dir.ant.anthropic.filesystem"
    ext.mkdir(parents=True)
    (ext / "manifest.json").write_text('{"name":"Filesystem"}')
    (base / "claude_desktop_config.json").write_text(
        json.dumps({"mcpServers": {"my-mcp": {"command": "node"}}}))
    (base / "extensions-installations.json").write_text(
        json.dumps({"extensions": {"ant.dir.ant.anthropic.filesystem": {}}}))


def test_install_imports_extensions_from_default_profile(tmp_path, monkeypatch):
    default_dir = tmp_path / "Claude"
    base_dir = tmp_path / "Claude-3p"
    la_dir = tmp_path / "LaunchAgents"
    _populate_default_profile(default_dir)
    _stub_side_effects(monkeypatch)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "install", "--no-launch", "--no-autostart",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
        "--default-base-dir", str(default_dir),
        "--cdo-exec", "/x/cdo",
    ])
    assert result.exit_code == 0, result.output

    copied = base_dir / "Claude Extensions" / \
        "ant.dir.ant.anthropic.filesystem" / "manifest.json"
    assert copied.exists()
    cfg = json.loads((base_dir / "claude_desktop_config.json").read_text())
    assert cfg["mcpServers"]["my-mcp"]["command"] == "node"
    # Summary line is shown so the user knows the import happened.
    assert "Imported" in result.output or "extension" in result.output.lower()


def test_install_no_import_default_skips_import(tmp_path, monkeypatch):
    default_dir = tmp_path / "Claude"
    base_dir = tmp_path / "Claude-3p"
    la_dir = tmp_path / "LaunchAgents"
    _populate_default_profile(default_dir)
    _stub_side_effects(monkeypatch)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "install", "--no-launch", "--no-autostart", "--no-import-default",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
        "--default-base-dir", str(default_dir),
        "--cdo-exec", "/x/cdo",
    ])
    assert result.exit_code == 0, result.output

    # No extensions were copied.
    assert not (base_dir / "Claude Extensions").exists()
    assert not (base_dir / "claude_desktop_config.json").exists()


def test_install_import_does_not_clobber_existing_3p_extensions(tmp_path,
                                                                monkeypatch):
    """If the 3p profile already has its own extensions (e.g. from a
    previous install run), default-profile import should NOT overwrite
    them. Re-running install must be safe."""
    default_dir = tmp_path / "Claude"
    base_dir = tmp_path / "Claude-3p"
    la_dir = tmp_path / "LaunchAgents"
    _populate_default_profile(default_dir)
    base_dir.mkdir()
    (base_dir / "claude_desktop_config.json").write_text(
        json.dumps({"mcpServers": {"already-there": {"command": "go"}}}))
    _stub_side_effects(monkeypatch)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "install", "--no-launch", "--no-autostart",
        "--base-dir", str(base_dir),
        "--launch-agent-dir", str(la_dir),
        "--default-base-dir", str(default_dir),
        "--cdo-exec", "/x/cdo",
    ])
    assert result.exit_code == 0, result.output

    cfg = json.loads((base_dir / "claude_desktop_config.json").read_text())
    assert "already-there" in cfg["mcpServers"]
    assert "my-mcp" not in cfg["mcpServers"]
