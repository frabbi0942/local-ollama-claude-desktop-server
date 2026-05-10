"""Tests for importing connectors/extensions from the default Claude
profile (~/Library/Application Support/Claude/) into the Claude-3p
profile (~/Library/Application Support/Claude-3p/).

Why this exists: 3P mode runs Claude.app against an isolated Electron
user-data-dir, so none of the user's previously-installed Claude
Extensions or local stdio MCP servers carry over automatically. This
helper imports the static, profile-portable config files so the user
doesn't have to reinstall every connector by hand after `cdo install`.

Hard rule (asserted below): we MUST NOT copy Electron runtime state
(Cookies, Local State, IndexedDB, Session Storage, Cache, *-journal,
DIPS-wal). Those are tied to the source profile's encryption key and
have on-disk locks; copying them produces a wedged Claude-3p profile.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from cdo.installer import (
    Claude3pPaths,
    ClaudeDefaultPaths,
    import_from_default_profile,
)


def _populate_default_profile(base: Path) -> None:
    """Build a fixture default profile that mirrors the structure of a
    real ~/Library/Application Support/Claude/ on macOS."""
    base.mkdir(parents=True, exist_ok=True)

    # The .dxt extension bundles (one fake, just a manifest is enough).
    ext_dir = base / "Claude Extensions" / "ant.dir.ant.anthropic.filesystem"
    ext_dir.mkdir(parents=True)
    (ext_dir / "manifest.json").write_text(json.dumps(
        {"name": "Filesystem", "version": "0.2.2"}))

    # Per-extension settings (often holds user_config values).
    settings_dir = base / "Claude Extensions Settings"
    settings_dir.mkdir(parents=True)
    (settings_dir / "ant.dir.ant.anthropic.filesystem.json").write_text(
        json.dumps({"allowed_directories": ["/Users/me/code"]}))

    # The installation manifest Claude reads at startup.
    (base / "extensions-installations.json").write_text(json.dumps(
        {"extensions": {
            "ant.dir.ant.anthropic.filesystem": {"version": "0.2.2"}}}))

    # Local stdio MCP config + user preferences.
    (base / "claude_desktop_config.json").write_text(json.dumps(
        {"mcpServers": {"my-mcp": {"command": "node", "args": ["x.js"]}},
         "preferences": {"sidebarMode": "chat"}}))

    # Electron runtime state — these MUST NOT be copied.
    (base / "Cookies").write_bytes(b"\x00\x01encrypted")
    (base / "Local State").write_text(json.dumps({"os_crypt": {"encrypted_key": "x"}}))
    (base / "Cookies-journal").write_bytes(b"")
    (base / "DIPS-wal").write_bytes(b"")
    cache_dir = base / "Cache"
    cache_dir.mkdir()
    (cache_dir / "data_0").write_bytes(b"junk")


def test_import_copies_claude_extensions_directory(tmp_path: Path):
    src = ClaudeDefaultPaths(base_dir=tmp_path / "Claude")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    _populate_default_profile(src.base_dir)
    dst.base_dir.mkdir()  # 3p was already provisioned by `cdo install`

    import_from_default_profile(src, dst)

    copied = dst.base_dir / "Claude Extensions" / \
        "ant.dir.ant.anthropic.filesystem" / "manifest.json"
    assert copied.exists()
    assert json.loads(copied.read_text())["name"] == "Filesystem"


def test_import_copies_extension_settings_and_manifest(tmp_path: Path):
    src = ClaudeDefaultPaths(base_dir=tmp_path / "Claude")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    _populate_default_profile(src.base_dir)

    import_from_default_profile(src, dst)

    settings = dst.base_dir / "Claude Extensions Settings" / \
        "ant.dir.ant.anthropic.filesystem.json"
    manifest = dst.base_dir / "extensions-installations.json"
    assert settings.exists()
    assert json.loads(settings.read_text()) == {
        "allowed_directories": ["/Users/me/code"]}
    assert manifest.exists()
    assert "ant.dir.ant.anthropic.filesystem" in \
        json.loads(manifest.read_text())["extensions"]


def test_import_copies_claude_desktop_config_with_mcp_servers(tmp_path: Path):
    """The local-stdio MCP servers configured via Developer Settings
    UI live in claude_desktop_config.json. They MUST be ported, since
    in 3P mode the user has no other path to register them."""
    src = ClaudeDefaultPaths(base_dir=tmp_path / "Claude")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    _populate_default_profile(src.base_dir)

    summary = import_from_default_profile(src, dst)

    cfg = json.loads(
        (dst.base_dir / "claude_desktop_config.json").read_text())
    assert cfg["mcpServers"]["my-mcp"]["command"] == "node"
    assert summary.mcp_servers_copied == 1


def test_import_does_not_copy_electron_runtime_state(tmp_path: Path):
    """Hard rule: Cookies / Local State / Cache / journal files MUST
    NOT be copied. Doing so would corrupt the 3p profile because those
    files hold encryption keys and on-disk locks bound to the source
    profile.
    """
    src = ClaudeDefaultPaths(base_dir=tmp_path / "Claude")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    _populate_default_profile(src.base_dir)

    import_from_default_profile(src, dst)

    forbidden = ["Cookies", "Local State", "Cookies-journal",
                 "DIPS-wal", "Cache"]
    for name in forbidden:
        assert not (dst.base_dir / name).exists(), \
            f"{name} must not be imported into Claude-3p"


def test_import_skips_missing_source_items_without_error(tmp_path: Path):
    """An empty default profile should produce a clean summary, not
    an exception. Edge case: brand-new macOS user."""
    src = ClaudeDefaultPaths(base_dir=tmp_path / "Claude")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    src.base_dir.mkdir()  # exists but contains nothing

    summary = import_from_default_profile(src, dst)

    assert summary.extensions_copied == 0
    assert summary.mcp_servers_copied == 0
    # Each importable item should be listed as skipped.
    assert any("Claude Extensions" in s for s in summary.skipped)
    assert any("claude_desktop_config.json" in s for s in summary.skipped)


def test_import_skips_when_source_dir_does_not_exist(tmp_path: Path):
    src = ClaudeDefaultPaths(base_dir=tmp_path / "no-such-dir")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")

    summary = import_from_default_profile(src, dst)

    assert summary.extensions_copied == 0
    assert any("does not exist" in s for s in summary.skipped)
    assert not dst.base_dir.exists()


def test_import_no_overwrite_preserves_existing_3p_files(tmp_path: Path):
    """If the user manually configured a connector inside the 3p
    profile already, the import MUST NOT clobber it."""
    src = ClaudeDefaultPaths(base_dir=tmp_path / "Claude")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    _populate_default_profile(src.base_dir)
    dst.base_dir.mkdir()
    (dst.base_dir / "claude_desktop_config.json").write_text(
        json.dumps({"mcpServers": {"my-3p-only-mcp": {"command": "go"}}}))

    summary = import_from_default_profile(src, dst)

    body = json.loads(
        (dst.base_dir / "claude_desktop_config.json").read_text())
    assert "my-3p-only-mcp" in body["mcpServers"]
    assert "my-mcp" not in body["mcpServers"]
    assert any("claude_desktop_config.json" in s for s in summary.skipped)


def test_import_with_overwrite_replaces_existing(tmp_path: Path):
    src = ClaudeDefaultPaths(base_dir=tmp_path / "Claude")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    _populate_default_profile(src.base_dir)
    dst.base_dir.mkdir()
    (dst.base_dir / "claude_desktop_config.json").write_text(
        json.dumps({"mcpServers": {"old": {"command": "x"}}}))

    import_from_default_profile(src, dst, overwrite=True)

    body = json.loads(
        (dst.base_dir / "claude_desktop_config.json").read_text())
    assert body["mcpServers"] == {
        "my-mcp": {"command": "node", "args": ["x.js"]}}


def test_import_summary_counts_extensions(tmp_path: Path):
    src = ClaudeDefaultPaths(base_dir=tmp_path / "Claude")
    dst = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    base = src.base_dir
    base.mkdir(parents=True)
    for name in ("ant.foo", "ant.bar", "ant.baz"):
        (base / "Claude Extensions" / name).mkdir(parents=True)
        (base / "Claude Extensions" / name / "manifest.json").write_text("{}")

    summary = import_from_default_profile(src, dst)

    assert summary.extensions_copied == 3
