"""cdo command-line entry point."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import click

from cdo import __version__, installer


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


@main.command(help="Install Claude-3p gateway config + LaunchAgent.")
@click.option("--launch/--no-launch", default=True,
              help="Open Claude.app in 3P mode after install.")
@click.option("--autostart/--no-autostart", default=True,
              help="Install LaunchAgent so cdo serve runs at login.")
@click.option("--base-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override Claude-3p base directory (test only).")
@click.option("--launch-agent-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override LaunchAgent base directory (test only).")
@click.option("--cdo-exec", default=None,
              help="Path to cdo binary for LaunchAgent (defaults to which cdo).")
def install(launch: bool, autostart: bool,
            base_dir: Path | None, launch_agent_dir: Path | None,
            cdo_exec: str | None) -> None:
    from cdo.config import load_config

    cfg = load_config()
    paths = installer.Claude3pPaths(
        base_dir=base_dir or installer._default_base_dir())
    la_paths = installer.LaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())

    gateway_url = f"http://{cfg.server.host}:{cfg.server.port}"

    click.echo("Quitting Claude.app if running...")
    installer.quit_claude_app()

    # NOTE on order: `ollama launch claude-desktop --config` (called below)
    # OVERWRITES the gateway config with `https://ollama.com`. So when
    # --launch is set we must run it FIRST, then write our correct config
    # on top. Without --launch we simply write our config and stop.
    if launch:
        click.echo("Pointing Claude.app at Claude-3p profile...")
        installer.run_ollama_launch_config()

    click.echo(f"Writing Claude-3p config to {paths.config_file}")
    installer.write_claude3p_config(
        paths,
        gateway_url=gateway_url,
        gateway_api_key="cdo",
    )

    if autostart:
        exec_path = cdo_exec or shutil.which("cdo") or sys.argv[0]
        click.echo(f"Installing LaunchAgent at {la_paths.plist_file}")
        installer.write_launch_agent(la_paths, cdo_exec_path=exec_path)
        installer.load_launch_agent(la_paths)
        click.echo("✓ LaunchAgent loaded — cdo serve will start at login.")
    else:
        click.echo("Skipping LaunchAgent install (--no-autostart)")

    if launch:
        installer.open_claude_app()
        click.echo(f"✓ Claude.app opened in 3P mode (gateway = {gateway_url})")
    else:
        click.echo("Skipping launch (--no-launch). Run `cdo launch` to start.")


@main.command(help="Remove Claude-3p config + LaunchAgent.")
@click.option("--base-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override Claude-3p base directory (test only).")
@click.option("--launch-agent-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override LaunchAgent base directory (test only).")
def restore(base_dir: Path | None, launch_agent_dir: Path | None) -> None:
    paths = installer.Claude3pPaths(
        base_dir=base_dir or installer._default_base_dir())
    la_paths = installer.LaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())

    click.echo("Quitting Claude.app if running...")
    installer.quit_claude_app()

    click.echo("Unloading LaunchAgent...")
    installer.unload_launch_agent(la_paths)
    installer.remove_launch_agent(la_paths)

    click.echo(f"Removing {paths.base_dir}")
    installer.remove_claude3p_config(paths)

    click.echo("Reopening Claude.app in default mode...")
    installer.open_claude_app()
    click.echo("✓ Restored.")


@main.command(help="Reopen Claude.app in 3P mode (config must already exist).")
def launch() -> None:
    installer.quit_claude_app()
    installer.run_ollama_launch_config()
    installer.open_claude_app()
    click.echo("✓ Claude.app opened in 3P mode")


@main.command(help="List configured aliases (alias → ollama tag).")
def models() -> None:
    from cdo.config import load_config

    cfg = load_config()
    if not cfg.aliases:
        click.echo("No aliases configured.")
        return
    for alias, target in cfg.aliases.items():
        click.echo(f"  {alias} → {target}")
    if cfg.default_model:
        click.echo(f"\ndefault_model: {cfg.default_model}")


@main.group(help="Inspect or edit the cdo config.")
def config() -> None:
    pass


@config.command("show", help="Print the effective merged config.")
def config_show() -> None:
    from cdo.config import load_config

    cfg = load_config()
    click.echo(cfg.model_dump_json(indent=2))


@main.command(help="Tail the cdo proxy log.")
@click.option("--path", "show_path", is_flag=True,
              help="Print the log path and exit.")
@click.option("-f", "--follow", "follow", is_flag=True,
              help="Follow log output (like tail -f).")
def logs(show_path: bool, follow: bool) -> None:
    log_path = Path.home() / "Library" / "Logs" / "cdo" / "cdo.log"
    if show_path or not log_path.exists():
        click.echo(str(log_path))
        if not log_path.exists() and not show_path:
            click.echo("(log file does not exist yet)")
        return
    import subprocess
    cmd = ["tail"]
    if follow:
        cmd.append("-f")
    cmd.append(str(log_path))
    subprocess.run(cmd)
