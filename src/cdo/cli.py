"""cdo command-line entry point."""

from __future__ import annotations

import shutil
import sys
import time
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
@click.option("--import-default/--no-import-default", default=True,
              help="Copy Claude Extensions + claude_desktop_config.json "
                   "from your default Claude profile into Claude-3p.")
@click.option("--base-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override Claude-3p base directory (test only).")
@click.option("--launch-agent-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override LaunchAgent base directory (test only).")
@click.option("--default-base-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override default Claude profile directory (test only).")
@click.option("--cdo-exec", default=None,
              help="Path to cdo binary for LaunchAgent (defaults to which cdo).")
def install(launch: bool, autostart: bool, import_default: bool,
            base_dir: Path | None, launch_agent_dir: Path | None,
            default_base_dir: Path | None,
            cdo_exec: str | None) -> None:
    from cdo.config import load_config

    cfg = load_config()
    paths = installer.Claude3pPaths(
        base_dir=base_dir or installer._default_base_dir())
    la_paths = installer.LaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())

    gateway_url = f"http://{cfg.server.host}:{cfg.server.port}"

    # Order of operations explanation (see docstrings on
    # installer.run_ollama_launch_3p for the full story):
    #
    #   With --launch:
    #     1. ollama launch claude-desktop      # quits Claude, writes BAD url,
    #                                          # relaunches Claude in 3P mode
    #     2. write_claude3p_config (CORRECT)   # overwrite the bad url
    #     3. quit + reopen Claude              # re-read corrected config
    #
    #   Without --launch:
    #     1. quit Claude (if running)
    #     2. write_claude3p_config (CORRECT)
    #     (LaunchAgent install only; user runs `cdo launch` later)

    if launch:
        # Bootstrap is a one-time event: `ollama launch claude-desktop` is
        # only needed if Claude has never run against the Claude-3p profile.
        # Skipping it on subsequent installs avoids the OLLAMA_API_KEY
        # requirement and the wasted relaunch.
        if installer.is_claude3p_bootstrapped(paths):
            click.echo("3P profile already bootstrapped — quitting Claude...")
            installer.quit_claude_app()
        else:
            click.echo("Bootstrapping Claude.app into 3P mode (one-time)...")
            installer.run_ollama_launch_3p()
            # CRITICAL: wait for Claude to finish writing the Electron
            # profile files before we proceed to overwrite its config or
            # quit it. Otherwise the profile is left half-baked and
            # subsequent --user-data-dir launches crash on startup.
            click.echo("Waiting for Claude to finish initializing the profile...")
            if not installer.wait_for_3p_bootstrap(paths):
                click.echo(
                    "✗ Claude did not finish bootstrapping within 30s. "
                    "This usually means `ollama launch claude-desktop` failed "
                    "(missing OLLAMA_API_KEY?) or Claude.app crashed. "
                    "Set OLLAMA_API_KEY and retry."
                )
                raise SystemExit(1)
            click.echo("✓ 3P profile bootstrapped")
            installer.quit_claude_app()
    else:
        click.echo("Quitting Claude.app if running...")
        installer.quit_claude_app()

    click.echo(f"Writing Claude-3p config to {paths.config_file}")
    # Register cdo-web-mcp INSIDE the gateway config under the
    # `managedMcpServers` field — that's the schema Claude Desktop's
    # safeParse actually validates (discovered by reverse-engineering
    # app.asar). It accepts only REMOTE MCP servers (URL + http/sse
    # transport), so cdo-web-mcp must run as an SSE server (LaunchAgent
    # below) and we register it by URL here.
    installer.write_claude3p_config(
        paths,
        gateway_url=gateway_url,
        gateway_api_key="cdo",
        managed_mcp_servers=[
            {"name": "cdo-web",    "url": "http://127.0.0.1:9378/sse",
             "transport": "sse"},
            {"name": "cdo-chrome", "url": "http://127.0.0.1:9379/sse",
             "transport": "sse"},
            {"name": "cdo-mac",    "url": "http://127.0.0.1:9380/sse",
             "transport": "sse"},
        ],
    )

    if import_default:
        # Pull the user's existing connectors (Claude Extensions + local
        # stdio MCP servers) over from the default Claude profile so 3P
        # mode isn't a blank slate. We never overwrite existing 3p files
        # — re-running install must be a no-op in that respect.
        default_paths = installer.ClaudeDefaultPaths(
            base_dir=default_base_dir
            or installer._default_claude_default_dir())
        click.echo(
            f"Importing connectors from {default_paths.base_dir}...")
        summary = installer.import_from_default_profile(
            default_paths, paths)
        if summary.extensions_copied or summary.mcp_servers_copied:
            click.echo(
                f"✓ Imported {summary.extensions_copied} extension(s) "
                f"and {summary.mcp_servers_copied} stdio MCP server(s)")
        else:
            click.echo("  (nothing to import)")
        for note in summary.skipped:
            click.echo(f"  · skipped: {note}")
    else:
        click.echo("Skipping default-profile import (--no-import-default)")

    if autostart:
        exec_path = cdo_exec or shutil.which("cdo") or sys.argv[0]
        click.echo(f"Installing LaunchAgent at {la_paths.plist_file}")
        installer.write_launch_agent(la_paths, cdo_exec_path=exec_path)
        installer.load_launch_agent(la_paths)
        click.echo("✓ LaunchAgent loaded — cdo serve will start at login.")

        # cdo-web-mcp (port 9378)
        web_mcp_la_paths = installer.WebMcpLaunchAgentPaths(
            base_dir=launch_agent_dir or installer._default_launch_agent_dir())
        web_mcp_exec = shutil.which("cdo-web-mcp") or sys.argv[0]
        click.echo(
            f"Installing web-mcp LaunchAgent at {web_mcp_la_paths.plist_file}")
        installer.write_web_mcp_launch_agent(
            web_mcp_la_paths, cdo_web_mcp_exec_path=web_mcp_exec)
        installer.load_web_mcp_launch_agent(web_mcp_la_paths)
        click.echo("✓ web-mcp LaunchAgent loaded (port 9378)")

        # cdo-chrome-mcp (port 9379)
        chrome_mcp_la_paths = installer.ChromeMcpLaunchAgentPaths(
            base_dir=launch_agent_dir or installer._default_launch_agent_dir())
        chrome_mcp_exec = shutil.which("cdo-chrome-mcp") or sys.argv[0]
        click.echo(
            f"Installing chrome-mcp LaunchAgent at "
            f"{chrome_mcp_la_paths.plist_file}")
        installer.write_chrome_mcp_launch_agent(
            chrome_mcp_la_paths, cdo_chrome_mcp_exec_path=chrome_mcp_exec)
        installer.load_chrome_mcp_launch_agent(chrome_mcp_la_paths)
        click.echo(
            "✓ chrome-mcp LaunchAgent loaded (port 9379) — "
            "start Chrome with --remote-debugging-port=9222 to enable")

        # cdo-mac-mcp (port 9380, safe mode)
        mac_mcp_la_paths = installer.MacMcpLaunchAgentPaths(
            base_dir=launch_agent_dir or installer._default_launch_agent_dir())
        mac_mcp_exec = shutil.which("cdo-mac-mcp") or sys.argv[0]
        click.echo(
            f"Installing mac-mcp LaunchAgent at "
            f"{mac_mcp_la_paths.plist_file}")
        installer.write_mac_mcp_launch_agent(
            mac_mcp_la_paths, cdo_mac_mcp_exec_path=mac_mcp_exec)
        installer.load_mac_mcp_launch_agent(mac_mcp_la_paths)
        click.echo("✓ mac-mcp LaunchAgent loaded (port 9380, safe mode)")
    else:
        click.echo("Skipping LaunchAgent install (--no-autostart)")

    if launch:
        click.echo("Restarting Claude.app to pick up corrected config...")
        installer.quit_claude_app()
        time.sleep(2)
        # Pass the Claude-3p user-data-dir so Claude.app loads our 3P
        # profile instead of the default (Anthropic-cloud) profile.
        # Without this, `open -a Claude` opens the default profile and
        # Claude is NOT in 3P mode regardless of any prior bootstrap.
        installer.open_claude_app(user_data_dir=paths.base_dir)
        click.echo(f"✓ Claude.app launched in 3P mode (gateway = {gateway_url})")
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

    web_mcp_la_paths = installer.WebMcpLaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())
    click.echo("Unloading web-mcp LaunchAgent...")
    installer.unload_web_mcp_launch_agent(web_mcp_la_paths)
    installer.remove_web_mcp_launch_agent(web_mcp_la_paths)

    chrome_mcp_la_paths = installer.ChromeMcpLaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())
    click.echo("Unloading chrome-mcp LaunchAgent...")
    installer.unload_chrome_mcp_launch_agent(chrome_mcp_la_paths)
    installer.remove_chrome_mcp_launch_agent(chrome_mcp_la_paths)

    mac_mcp_la_paths = installer.MacMcpLaunchAgentPaths(
        base_dir=launch_agent_dir or installer._default_launch_agent_dir())
    click.echo("Unloading mac-mcp LaunchAgent...")
    installer.unload_mac_mcp_launch_agent(mac_mcp_la_paths)
    installer.remove_mac_mcp_launch_agent(mac_mcp_la_paths)

    click.echo(f"Removing {paths.base_dir}")
    installer.remove_claude3p_config(paths)

    click.echo("Reopening Claude.app in default mode...")
    installer.open_claude_app()
    click.echo("✓ Restored.")


@main.command(
    "import-from-default",
    help="Copy connectors (Claude Extensions, claude_desktop_config.json) "
         "from your default Claude profile into the Claude-3p profile.")
@click.option("--overwrite/--no-overwrite", default=False,
              help="Replace files that already exist in the 3p profile. "
                   "Default: skip existing files.")
@click.option("--base-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override Claude-3p base directory (test only).")
@click.option("--default-base-dir", default=None,
              type=click.Path(file_okay=False, path_type=Path),
              help="Override default Claude profile directory (test only).")
def import_from_default(overwrite: bool, base_dir: Path | None,
                        default_base_dir: Path | None) -> None:
    """Backfill connectors from the default profile.

    Use this when you ran `cdo install` before the import feature
    shipped, or when you've installed new extensions in the default
    profile and want them mirrored into 3p.
    """
    paths = installer.Claude3pPaths(
        base_dir=base_dir or installer._default_base_dir())
    default_paths = installer.ClaudeDefaultPaths(
        base_dir=default_base_dir or installer._default_claude_default_dir())

    # Quit Claude first — Claude.app holds file handles on extension
    # state while running, and copying open files can produce truncated
    # JSON that the next launch then chokes on.
    click.echo("Quitting Claude.app if running...")
    installer.quit_claude_app()

    click.echo(
        f"Importing from {default_paths.base_dir} → {paths.base_dir}"
        + (" (overwrite)" if overwrite else ""))
    summary = installer.import_from_default_profile(
        default_paths, paths, overwrite=overwrite)
    if summary.extensions_copied or summary.mcp_servers_copied:
        click.echo(
            f"✓ Imported {summary.extensions_copied} extension(s) "
            f"and {summary.mcp_servers_copied} stdio MCP server(s)")
    else:
        click.echo("  (nothing to import)")
    for note in summary.skipped:
        click.echo(f"  · skipped: {note}")
    if not overwrite and any("already" in n for n in summary.skipped):
        click.echo(
            "  hint: re-run with --overwrite to replace existing 3p files")


@main.command(help="Reopen Claude.app in 3P mode (profile must be bootstrapped).")
def launch() -> None:
    """Reopen Claude.app pointed at the Claude-3p profile.

    Requires the 3P profile to already be bootstrapped (via a prior
    `cdo install --launch`). If it isn't, suggests running install first.

    This is a fast path — no Ollama auth required, no config rewrite,
    just a quit + reopen with --user-data-dir.
    """
    paths = installer.Claude3pPaths()

    if not installer.is_claude3p_bootstrapped(paths):
        click.echo(
            "✗ Claude-3p profile is not bootstrapped yet. "
            "Run: cdo install --launch  (one-time, needs OLLAMA_API_KEY)"
        )
        raise SystemExit(1)

    click.echo("Quitting Claude.app...")
    installer.quit_claude_app()
    time.sleep(2)
    installer.open_claude_app(user_data_dir=paths.base_dir)
    click.echo(f"✓ Claude.app opened in 3P mode (profile = {paths.base_dir})")


@main.command(help="Launch a side Chrome bound to --remote-debugging-port (for cdo-chrome-mcp).")
@click.option("--port", type=int, default=9222,
              help="DevTools Protocol port (default 9222, matches cdo-chrome-mcp).")
@click.option("--user-data-dir", default=None,
              help="Chrome profile directory (default ~/.chrome-cdp).")
def chrome(port: int, user_data_dir: str | None) -> None:
    """Spawn a side Chrome bound to a DevTools port.

    macOS LaunchServices is unreliable for `open -na ... --args
    --remote-debugging-port=...` — when Chrome is already running,
    LaunchServices treats the second invocation as a focus request
    and discards the flags. This command exec's the Chrome binary
    directly via subprocess.Popen so the flags definitely take effect.

    The spawned Chrome runs alongside any existing Chrome (separate
    user-data-dir = independent profile, so cookies/extensions won't
    collide). It's the surface cdo-chrome-mcp talks to.
    """
    import subprocess

    chrome_bin = (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    )
    if not Path(chrome_bin).exists():
        click.echo(f"✗ Chrome not found at {chrome_bin}")
        click.echo("  Install Google Chrome from https://google.com/chrome")
        raise SystemExit(1)

    profile_dir = Path(user_data_dir or (Path.home() / ".chrome-cdp"))
    profile_dir.mkdir(parents=True, exist_ok=True)

    log_path = Path("/tmp") / f"chrome-cdp-{port}.log"

    click.echo(
        f"Launching Chrome on port {port} with profile {profile_dir}...")
    log_fp = log_path.open("w")
    subprocess.Popen(
        [chrome_bin, f"--remote-debugging-port={port}",
         f"--user-data-dir={profile_dir}"],
        stdout=log_fp,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )

    # Poll until the DevTools endpoint responds, up to 10s.
    import httpx as _httpx
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            r = _httpx.get(f"http://localhost:{port}/json/version",
                           timeout=1.0)
            if r.status_code == 200:
                browser = r.json().get("Browser", "?")
                click.echo(f"✓ Chrome ready on :{port} ({browser})")
                click.echo(f"  Logs: {log_path}")
                return
        except Exception:
            pass
        time.sleep(0.3)

    click.echo(
        f"⚠ Chrome did not respond on :{port} within 10s. "
        f"Check {log_path} for errors.")
    raise SystemExit(1)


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
