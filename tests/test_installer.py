import json
from pathlib import Path

import pytest

from cdo.installer import (
    Claude3pPaths,
    write_claude3p_config,
    remove_claude3p_config,
)


def test_write_claude3p_config_creates_files(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_claude3p_config(paths, gateway_url="http://127.0.0.1:4000",
                          gateway_api_key="cdo")
    cfg_file = paths.config_file
    meta_file = paths.meta_file
    assert cfg_file.exists()
    assert meta_file.exists()
    body = json.loads(cfg_file.read_text())
    assert body["inferenceProvider"] == "gateway"
    assert body["inferenceGatewayBaseUrl"] == "http://127.0.0.1:4000"
    assert body["inferenceGatewayApiKey"] == "cdo"
    assert body["disableDeploymentModeChooser"] is True
    meta = json.loads(meta_file.read_text())
    assert meta == {"entries": ["00000000-0000-4000-8000-000000000114"]}


def test_write_claude3p_config_idempotent(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_claude3p_config(paths, gateway_url="http://127.0.0.1:4000",
                          gateway_api_key="cdo")
    write_claude3p_config(paths, gateway_url="http://127.0.0.1:4000",
                          gateway_api_key="cdo")
    body = json.loads(paths.config_file.read_text())
    assert body["inferenceGatewayBaseUrl"] == "http://127.0.0.1:4000"


def test_remove_claude3p_config_deletes_directory(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "Claude-3p")
    write_claude3p_config(paths, gateway_url="http://127.0.0.1:4000",
                          gateway_api_key="cdo")
    assert paths.base_dir.exists()
    remove_claude3p_config(paths)
    assert not paths.base_dir.exists()


def test_remove_claude3p_config_idempotent(tmp_path: Path):
    paths = Claude3pPaths(base_dir=tmp_path / "does-not-exist")
    # Should not raise
    remove_claude3p_config(paths)


def test_default_paths_point_at_application_support():
    paths = Claude3pPaths()
    assert "Application Support" in str(paths.base_dir)
    assert paths.base_dir.name == "Claude-3p"
    assert paths.config_file.name == "00000000-0000-4000-8000-000000000114.json"
    assert paths.meta_file.name == "_meta.json"
