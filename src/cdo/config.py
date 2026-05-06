"""Config loader. YAML-driven with sensible defaults."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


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


class FamiliesConfig(BaseModel):
    """User-configurable model family lists for capability detection.

    Used by `OllamaClient.model_supports` as a fallback when Ollama's
    `/api/show` doesn't return a `capabilities` field (older Ollama, or
    models with stale metadata).

    The lists below extend the built-in defaults shipped with cdo.
    See `cdo.ollama_client.BUILTIN_VISION_FAMILIES` and
    `BUILTIN_TOOL_FAMILIES` for the baked-in lists.
    """
    vision: list[str] = Field(default_factory=list)
    tools: list[str] = Field(default_factory=list)


class Config(BaseModel):
    model_config = ConfigDict(extra="allow")

    server: ServerConfig = Field(default_factory=ServerConfig)
    ollama: OllamaConfig = Field(default_factory=OllamaConfig)
    sanitizer: SanitizerConfig = Field(default_factory=SanitizerConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    media: MediaConfig = Field(default_factory=MediaConfig)
    families: FamiliesConfig = Field(default_factory=FamiliesConfig)
    aliases: dict[str, str] = Field(default_factory=dict)
    default_model: str | None = None


_DEFAULT_CONFIG_PATH = Path.home() / ".config" / "cdo" / "config.yaml"


def _default_path() -> Path:
    override = os.environ.get("CDO_CONFIG")
    return Path(override) if override else _DEFAULT_CONFIG_PATH


def load_config(path: Path | None = None) -> Config:
    """Load config from YAML; return defaults if the file is missing."""
    p = path or _default_path()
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
