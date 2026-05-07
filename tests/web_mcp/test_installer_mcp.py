import json
from pathlib import Path

from cdo.installer import (
    Claude3pPaths,
    write_mcp_config,
    remove_mcp_config_entry,
)


def test_write_mcp_config_creates_file_when_missing(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_mcp_config(paths, server_name="cdo-web", command="cdo-web-mcp",
                     env={"CAMOFOX_URL": "http://localhost:9377"})
    cfg_file = paths.base_dir / "mcp.json"
    assert cfg_file.exists()
    body = json.loads(cfg_file.read_text())
    assert "mcpServers" in body
    assert body["mcpServers"]["cdo-web"]["command"] == "cdo-web-mcp"
    assert body["mcpServers"]["cdo-web"]["env"]["CAMOFOX_URL"] == "http://localhost:9377"


def test_write_mcp_config_merges_into_existing(tmp_path: Path):
    """Pre-existing mcp.json with other servers must be preserved."""
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    paths.base_dir.mkdir(parents=True)
    pre_existing = {"mcpServers": {"someone-else": {"command": "other-mcp"}}}
    (paths.base_dir / "mcp.json").write_text(json.dumps(pre_existing))

    write_mcp_config(paths, server_name="cdo-web", command="cdo-web-mcp", env={})

    body = json.loads((paths.base_dir / "mcp.json").read_text())
    assert "someone-else" in body["mcpServers"]  # preserved
    assert "cdo-web" in body["mcpServers"]       # added


def test_write_mcp_config_idempotent(tmp_path: Path):
    """Running write twice with the same name updates, doesn't duplicate."""
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_mcp_config(paths, server_name="cdo-web", command="v1", env={})
    write_mcp_config(paths, server_name="cdo-web", command="v2", env={})

    body = json.loads((paths.base_dir / "mcp.json").read_text())
    assert body["mcpServers"]["cdo-web"]["command"] == "v2"
    # Only one entry under that name (no duplicates).
    assert list(body["mcpServers"].keys()).count("cdo-web") == 1


def test_remove_mcp_config_entry_drops_only_that_server(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    paths.base_dir.mkdir(parents=True)
    (paths.base_dir / "mcp.json").write_text(json.dumps({
        "mcpServers": {
            "cdo-web": {"command": "cdo-web-mcp"},
            "other": {"command": "other-mcp"},
        }
    }))

    remove_mcp_config_entry(paths, server_name="cdo-web")

    body = json.loads((paths.base_dir / "mcp.json").read_text())
    assert "cdo-web" not in body["mcpServers"]
    assert "other" in body["mcpServers"]


def test_remove_mcp_config_entry_no_op_if_file_missing(tmp_path: Path):
    """Should not raise if mcp.json doesn't exist."""
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    remove_mcp_config_entry(paths, server_name="cdo-web")
