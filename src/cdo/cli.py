"""cdo command-line entry point."""

from __future__ import annotations

import click

from cdo import __version__


@click.group(help="Run Claude Desktop on local Ollama models.")
@click.version_option(__version__, "--version", "-V", prog_name="cdo")
def main() -> None:
    """Top-level cdo command."""


@main.command(help="Run the proxy server in the foreground.")
@click.option("--host", default=None, help="Bind host (overrides config).")
@click.option("--port", type=int, default=None, help="Bind port (overrides config).")
def serve(host: str | None, port: int | None) -> None:
    from cdo.config import load_config
    import uvicorn

    cfg = load_config()
    uvicorn.run(
        "cdo.server:app",
        host=host or cfg.server.host,
        port=port or cfg.server.port,
        log_level=cfg.server.log_level,
        reload=False,
    )


@main.command(help="Diagnose proxy + Ollama configuration.")
def doctor() -> None:
    from cdo.cli_doctor import run_doctor
    raise SystemExit(run_doctor())
