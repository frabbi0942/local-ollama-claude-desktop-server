from pathlib import Path

import pytest

from cdo.config import Config, load_config, resolve_alias


def test_default_config_returns_sane_values():
    cfg = Config()
    assert cfg.ollama.base_url == "http://127.0.0.1:11434"
    assert cfg.server.host == "127.0.0.1"
    assert cfg.server.port == 4000
    assert cfg.aliases == {}
    assert cfg.default_model is None
    assert cfg.sanitizer.thinking_handling == "extract"
    assert cfg.tools.enabled is True


def test_load_config_from_yaml(tmp_path: Path):
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text("""
server:
  port: 4001
ollama:
  base_url: http://127.0.0.1:9999
aliases:
  claude-opus-4-7: qwen3:32b
default_model: qwen3:14b
""")
    cfg = load_config(yaml_path)
    assert cfg.server.port == 4001
    assert cfg.ollama.base_url == "http://127.0.0.1:9999"
    assert cfg.aliases["claude-opus-4-7"] == "qwen3:32b"
    assert cfg.default_model == "qwen3:14b"


def test_load_config_missing_file_returns_defaults(tmp_path: Path):
    cfg = load_config(tmp_path / "does-not-exist.yaml")
    assert cfg.ollama.base_url == "http://127.0.0.1:11434"


def test_resolve_alias_uses_map():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    cfg.default_model = "qwen3:14b"
    assert resolve_alias(cfg, "claude-opus-4-7") == "qwen3:32b"


def test_resolve_alias_falls_back_to_default():
    cfg = Config()
    cfg.aliases = {"claude-opus-4-7": "qwen3:32b"}
    cfg.default_model = "qwen3:14b"
    assert resolve_alias(cfg, "claude-haiku-4-5") == "qwen3:14b"


def test_resolve_alias_passthrough_when_no_default():
    cfg = Config()
    cfg.aliases = {}
    cfg.default_model = None
    # If neither alias nor default applies, pass through the raw model name
    # so callers can still target a specific Ollama tag directly.
    assert resolve_alias(cfg, "qwen3:32b") == "qwen3:32b"


def test_load_config_honors_env_var(tmp_path, monkeypatch):
    yaml_path = tmp_path / "cfg.yaml"
    yaml_path.write_text("server:\n  port: 4242\n")
    monkeypatch.setenv("CDO_CONFIG", str(yaml_path))
    cfg = load_config()
    assert cfg.server.port == 4242


def test_families_config_default_empty():
    cfg = Config()
    assert cfg.families.vision == []
    assert cfg.families.tools == []


def test_families_config_loaded_from_yaml(tmp_path):
    yaml_path = tmp_path / "config.yaml"
    yaml_path.write_text("""
families:
  vision:
    - bakllava
    - internvl
  tools:
    - mistral-small
""")
    cfg = load_config(yaml_path)
    assert cfg.families.vision == ["bakllava", "internvl"]
    assert cfg.families.tools == ["mistral-small"]
