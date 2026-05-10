"""Tests for the standalone `cdo import-from-default` subcommand.

Use case: the user already ran `cdo install` (before the import-default
feature shipped) and just wants to backfill connectors without going
through the full install dance again.
"""
import json
from pathlib import Path

from click.testing import CliRunner

from cdo.cli import main as cli
from cdo import installer


def _populate(base: Path) -> None:
    base.mkdir(parents=True, exist_ok=True)
    ext = base / "Claude Extensions" / "ant.foo"
    ext.mkdir(parents=True)
    (ext / "manifest.json").write_text('{"name":"Foo"}')
    (base / "claude_desktop_config.json").write_text(
        json.dumps({"mcpServers": {"x": {"command": "x"}}}))


def test_import_from_default_subcommand_copies_connectors(tmp_path,
                                                          monkeypatch):
    default_dir = tmp_path / "Claude"
    base_dir = tmp_path / "Claude-3p"
    _populate(default_dir)
    base_dir.mkdir()  # 3p already exists from a prior install
    monkeypatch.setattr(installer, "quit_claude_app", lambda: None)
    monkeypatch.setattr(installer, "open_claude_app", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "import-from-default",
        "--base-dir", str(base_dir),
        "--default-base-dir", str(default_dir),
    ])
    assert result.exit_code == 0, result.output

    assert (base_dir / "Claude Extensions" / "ant.foo" /
            "manifest.json").exists()
    assert (base_dir / "claude_desktop_config.json").exists()


def test_import_from_default_supports_overwrite_flag(tmp_path, monkeypatch):
    default_dir = tmp_path / "Claude"
    base_dir = tmp_path / "Claude-3p"
    _populate(default_dir)
    base_dir.mkdir()
    (base_dir / "claude_desktop_config.json").write_text(
        json.dumps({"mcpServers": {"old": {"command": "old"}}}))
    monkeypatch.setattr(installer, "quit_claude_app", lambda: None)
    monkeypatch.setattr(installer, "open_claude_app", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "import-from-default", "--overwrite",
        "--base-dir", str(base_dir),
        "--default-base-dir", str(default_dir),
    ])
    assert result.exit_code == 0, result.output

    cfg = json.loads(
        (base_dir / "claude_desktop_config.json").read_text())
    assert "x" in cfg["mcpServers"]
    assert "old" not in cfg["mcpServers"]


def test_import_from_default_quits_claude_before_copy(tmp_path, monkeypatch):
    """File locks: Claude.app must be quit before copying. Otherwise
    extension settings (and especially the Local Storage / IndexedDB
    we *don't* copy) can be in inconsistent states."""
    default_dir = tmp_path / "Claude"
    base_dir = tmp_path / "Claude-3p"
    _populate(default_dir)
    base_dir.mkdir()
    quit_calls: list[str] = []
    monkeypatch.setattr(
        installer, "quit_claude_app",
        lambda: quit_calls.append("quit"))
    monkeypatch.setattr(installer, "open_claude_app", lambda *a, **k: None)

    runner = CliRunner()
    result = runner.invoke(cli, [
        "import-from-default",
        "--base-dir", str(base_dir),
        "--default-base-dir", str(default_dir),
    ])
    assert result.exit_code == 0, result.output
    assert quit_calls == ["quit"]
