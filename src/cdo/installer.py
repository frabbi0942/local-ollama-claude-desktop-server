"""macOS installer: Claude-3p config + LaunchAgent + Claude.app lifecycle."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path

_CONFIG_UUID = "00000000-0000-4000-8000-000000000114"


def _default_base_dir() -> Path:
    return Path.home() / "Library" / "Application Support" / "Claude-3p"


@dataclass
class Claude3pPaths:
    """Filesystem layout under Claude.app's alternate user-data directory."""

    base_dir: Path = field(default_factory=_default_base_dir)

    @property
    def config_dir(self) -> Path:
        return self.base_dir / "configLibrary"

    @property
    def config_file(self) -> Path:
        return self.config_dir / f"{_CONFIG_UUID}.json"

    @property
    def meta_file(self) -> Path:
        return self.config_dir / "_meta.json"


def write_claude3p_config(
    paths: Claude3pPaths, *, gateway_url: str, gateway_api_key: str
) -> None:
    """Write the gateway config files Claude.app reads in 3P mode."""
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    cfg = {
        "inferenceProvider": "gateway",
        "inferenceGatewayBaseUrl": gateway_url,
        "inferenceGatewayApiKey": gateway_api_key,
        "disableDeploymentModeChooser": True,
    }
    paths.config_file.write_text(json.dumps(cfg, indent=2))
    meta = {"entries": [_CONFIG_UUID]}
    paths.meta_file.write_text(json.dumps(meta))


def remove_claude3p_config(paths: Claude3pPaths) -> None:
    """Remove the Claude-3p directory entirely. No-op if absent."""
    if paths.base_dir.exists():
        shutil.rmtree(paths.base_dir)
