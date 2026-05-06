"""Config loader. YAML-driven with sensible defaults."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 4000
    log_level: Literal["debug", "info", "warning", "error"] = "info"


class OllamaConfig(BaseModel):
    base_url: str = "http://127.0.0.1:11434"
    request_timeout: int = 600
    keep_alive: str = "30m"


class SanitizerConfig(BaseModel):
    drop_template_tokens: bool = True
    thinking_handling: Literal["extract", "drop", "passthrough"] = "extract"
    max_tag_length: int = 64


class ToolsConfig(BaseModel):
    enabled: bool = True
    unsupported_model_behavior: Literal["warn", "error", "silent_fallback"] = "warn"


class MediaConfig(BaseModel):
    """Plan A: not used. Plan B will populate."""
    max_image_dimension: int = 1568
    max_pdf_pages: int = 20
    pdf_render_dpi: int = 150
    pdf_extract_text: bool = True
    fetch_url_timeout: int = 30
    max_image_bytes: int = 20 * 1024 * 1024


class Config(BaseModel):
    model_config = ConfigDict(extra="allow")

    server: ServerConfig = ServerConfig()
    ollama: OllamaConfig = OllamaConfig()
    sanitizer: SanitizerConfig = SanitizerConfig()
    tools: ToolsConfig = ToolsConfig()
    media: MediaConfig = MediaConfig()
    aliases: dict[str, str] = {}
    default_model: str | None = None


_DEFAULT_PATH = Path(
    os.environ.get(
        "CDO_CONFIG", str(Path.home() / ".config" / "cdo" / "config.yaml")
    )
)


def load_config(path: Path | None = None) -> Config:
    """Load config from YAML; return defaults if the file is missing."""
    p = path or _DEFAULT_PATH
    if not p.exists():
        return Config()
    raw = yaml.safe_load(p.read_text()) or {}
    return Config.model_validate(raw)


def resolve_alias(cfg: Config, model: str) -> str:
    """Map a Claude-Desktop-supplied model name to an Ollama tag.

    Order: explicit alias map → default_model → passthrough.
    """
    if model in cfg.aliases:
        return cfg.aliases[model]
    if cfg.default_model:
        return cfg.default_model
    return model
