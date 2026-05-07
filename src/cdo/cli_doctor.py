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

    installed = set(names)

    # 2. All configured aliases resolve to installed models
    if cfg.aliases:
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

    # 4. Claude-3p profile bootstrap state — informational only.
    # Not having it bootstrapped isn't a failure (proxy works fine without
    # Claude.app), but flagging it surfaces "why isn't `cdo launch` working?"
    # before the user runs it.
    from cdo.installer import Claude3pPaths, is_claude3p_bootstrapped

    paths = Claude3pPaths()
    if is_claude3p_bootstrapped(paths):
        click.echo(f"✓ Claude-3p profile bootstrapped at {paths.base_dir}")
    else:
        click.echo(
            f"ℹ Claude-3p profile not bootstrapped. "
            f"Run `cdo install --launch` to set it up "
            f"(needs OLLAMA_API_KEY one time)."
        )

    # 5. MCP server reachability (informational — failures don't block).
    # These run as separate LaunchAgent processes; if any aren't responding,
    # the corresponding tools just won't work in Claude.
    import httpx

    _mcp_health_checks(httpx)

    # 6. Chrome DevTools Protocol — informational.
    # cdo-chrome-mcp depends on the user starting Chrome with
    # --remote-debugging-port=9222. Surface that requirement here.
    _chrome_cdp_health_check(httpx)

    if failures == 0:
        click.echo("\nAll checks passed.")
    else:
        click.echo(f"\n{failures} check(s) failed.")

    return failures


def _mcp_health_checks(httpx_module) -> None:
    """Probe the three MCP SSE endpoints. Informational only.

    SSE endpoints stream forever — we cannot use a plain `httpx.get`
    because it would wait for the server to close the connection and
    time out. Instead we open the stream, read the response headers,
    confirm 200 + text/event-stream, then close immediately.
    """
    for name, port, hint in (
        ("cdo-web-mcp",    9378, "camofox-browser must be running for tools to work"),
        ("cdo-chrome-mcp", 9379, "start Chrome with --remote-debugging-port=9222"),
        ("cdo-mac-mcp",    9380, "safe mode (read-only + notification/open allowlist)"),
    ):
        url = f"http://127.0.0.1:{port}/sse"
        try:
            with httpx_module.stream(
                "GET", url, timeout=2.0,
                headers={"Accept": "text/event-stream"},
            ) as r:
                ct = r.headers.get("content-type", "")
                if r.status_code == 200 and "text/event-stream" in ct:
                    click.echo(f"✓ {name} SSE on :{port} reachable — {hint}")
                elif r.status_code == 200:
                    click.echo(
                        f"ℹ {name} on :{port} answered 200 but "
                        f"content-type is {ct!r} (not text/event-stream)")
                else:
                    click.echo(
                        f"ℹ {name} on :{port} returned {r.status_code}")
        except Exception:
            click.echo(
                f"ℹ {name} on :{port} unreachable — "
                f"check `launchctl list | grep com.cdo`")


def _chrome_cdp_health_check(httpx_module) -> None:
    """Probe Chrome's DevTools Protocol endpoint. Informational only."""
    try:
        r = httpx_module.get(
            "http://localhost:9222/json/version", timeout=2.0)
        if r.status_code == 200:
            browser = r.json().get("Browser", "?")
            click.echo(f"✓ Chrome DevTools at :9222 reachable ({browser})")
        else:
            click.echo(f"ℹ Chrome :9222 returned {r.status_code}")
    except Exception:
        click.echo(
            "ℹ Chrome not reachable on :9222 — start Chrome with "
            "`--remote-debugging-port=9222` to enable cdo-chrome-mcp tools")
