"""Diagnostic checks for `cdo doctor`."""

from __future__ import annotations

import asyncio

import click

from cdo.config import Config, load_config
from cdo.errors import OllamaUnreachable
from cdo.ollama_client import OllamaClient


def run_doctor() -> int:
    """Run all checks. Returns 0 on success, non-zero if any check failed."""
    cfg = load_config()
    return asyncio.run(_run_async(cfg))


async def _run_async(cfg: Config) -> int:
    failures = 0

    # 1. Ollama reachable + at least one model installed
    client = OllamaClient(cfg.ollama.base_url)
    try:
        models = await client.list_models()
        names = [m["name"] for m in models]
        click.echo(f"✓ Ollama reachable at {cfg.ollama.base_url}")
        if not names:
            click.echo("✗ No Ollama models installed. Run: ollama pull qwen3:32b")
            failures += 1
        else:
            click.echo(f"✓ Found {len(names)} model(s): {', '.join(names)}")
    except OllamaUnreachable as e:
        click.echo(f"✗ {e.message}")
        failures += 1
        return failures  # No point continuing without Ollama

    # 2. All configured aliases resolve to installed models
    if cfg.aliases:
        installed = set(names)
        for alias, target in cfg.aliases.items():
            if target in installed:
                click.echo(f"✓ Alias '{alias}' → '{target}' is installed")
            else:
                click.echo(
                    f"✗ Alias '{alias}' → '{target}' is not installed. "
                    f"Run: ollama pull {target}"
                )
                failures += 1
    else:
        click.echo("ℹ No aliases configured (using passthrough mode)")

    # 3. Default model installed if set
    if cfg.default_model:
        if cfg.default_model in installed:
            click.echo(f"✓ default_model '{cfg.default_model}' is installed")
        else:
            click.echo(
                f"✗ default_model '{cfg.default_model}' is not installed. "
                f"Run: ollama pull {cfg.default_model}"
            )
            failures += 1

    if failures == 0:
        click.echo("\nAll checks passed.")
    else:
        click.echo(f"\n{failures} check(s) failed.")

    return failures
