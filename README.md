# cdo — Claude Desktop on Local Ollama

> **Open-source replacement for Ollama's gated cloud-only `ollama launch claude-desktop` feature.** Run Claude Desktop (including Cowork, with real web search) entirely on your local Ollama models.

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
![Status: v0.4.0 alpha](https://img.shields.io/badge/Status-v0.4.0_alpha-orange)
![Tests: 334 passing](https://img.shields.io/badge/Tests-334_passing-brightgreen)

## What you get

- **Full Claude Desktop UX** — chat, Cowork agent sessions, tool calling, vision, PDF documents — all routing inference to your local Ollama models instead of Anthropic's cloud.
- **Real web search inside Cowork**, powered by [camofox-browser](https://github.com/jo-inc/camofox-browser) (a fingerprint-spoofed Firefox built for AI agents). Not an LLM hallucination of search results — actual DuckDuckGo HTML scraped through a real browser.
- **Real Chrome control** via Chrome DevTools Protocol — `chrome_navigate`, `chrome_screenshot`, `chrome_evaluate` against your actual Chrome (logged-in sessions, real cookies). Start Chrome once with `--remote-debugging-port=9222`.
- **macOS automation (safe mode)** — clipboard, notifications, open app/URL, list running apps, frontmost app, text-to-speech, battery + screen info. No file paths, no arbitrary AppleScript — those are gated behind a future danger-mode flag.
- **One-command install** on macOS: `cdo install --launch`.
- **Fully offline after first-run bootstrap** — only the initial `ollama launch claude-desktop` step needs an Ollama account. Every subsequent restart works without internet.

## Why this exists

Ollama's official Claude Desktop integration is **cloud-only** and **paid** — it routes inference through Ollama Cloud, not your local models. Ollama Cloud's web search support is also limited.

This project does what Ollama Cloud does, but locally and freely:

```
Claude Desktop (3P mode)
   ├──Anthropic API──► cdo proxy (:4000)
   │                     │
   │                     └──Ollama API──► your local Ollama models
   │                                       (qwen3, gemma3, llama3.x, …)
   │
   ├──MCP/SSE──► cdo-web-mcp (:9378) ──HTTP──► camofox-browser (:9377)
   │                                              │
   │                                              └──Firefox──► real internet
   │
   ├──MCP/SSE──► cdo-chrome-mcp (:9379) ──CDP──► Chrome (:9222)
   │                                              │
   │                                              └──your real browser session
   │
   └──MCP/SSE──► cdo-mac-mcp (:9380) ──subprocess──► osascript / pbcopy / open
                                                       │
                                                       └──macOS automation (safe mode)
```

Five local services running side by side, no telemetry to Anthropic for inference, no Ollama Cloud subscription, no Anthropic API key burn.

## Quick start

### Prerequisites

- macOS (Linux/Windows support: TODO)
- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/) (`brew install uv`)
- [Ollama](https://ollama.com) (`brew install ollama`) running on `http://127.0.0.1:11434`
- An Ollama model that supports tools (e.g. `ollama pull qwen3:32b`)
- A vision-capable Ollama model if you'll use images/PDFs (`ollama pull gemma3:12b` or `qwen3-vl:32b`)
- An [Ollama API key](https://ollama.com/settings/keys) — **only for the one-time Claude Desktop bootstrap**, then never again
- (Optional but recommended for web search) [camofox-browser](https://github.com/jo-inc/camofox-browser) running at `localhost:9377`

### Install

```bash
git clone https://github.com/<your-handle>/cdo.git
cd cdo
uv tool install --editable .
```

`uv tool install` puts `cdo` and `cdo-web-mcp` on your PATH (`~/.local/bin/`).

### First run (one-time bootstrap)

```bash
export OLLAMA_API_KEY="sk-..."   # one-time, get one at ollama.com/settings/keys
cdo install --launch
```

This:
1. Tells Claude Desktop to use the alternate `Claude-3p` profile via `ollama launch claude-desktop`
2. Waits for the profile to fully initialize
3. Writes the local-proxy gateway config (with the correct `appliedId` schema and `managedMcpServers` array — see [docs/INTERNALS.md](docs/INTERNALS.md))
4. **Imports your existing connectors from the default Claude profile** — `Claude Extensions/`, `Claude Extensions Settings/`, `extensions-installations.json`, and `claude_desktop_config.json` are copied into `Claude-3p/` so 3P mode isn't a blank slate. Existing 3p files are never overwritten (re-running `cdo install` is safe). Pass `--no-import-default` to skip. See [What carries over from your default profile](#what-carries-over-from-your-default-profile) for the details and one important caveat.
5. Installs **four** LaunchAgents: `cdo serve` (proxy), `cdo-web-mcp` (camofox web tools), `cdo-chrome-mcp` (Chrome control via DevTools Protocol), `cdo-mac-mcp` (macOS automation, safe-mode allowlist)
6. Reopens Claude.app pointed at the 3P profile

`cdo doctor` verifies everything is healthy — should show six ✓ marks (Ollama + 3 MCP servers + bootstrap state + Chrome :9222 if running).

### Enable Chrome control (optional but recommended)

If you want the model to drive your real Chrome (the `chrome_navigate`, `chrome_screenshot`, `chrome_evaluate` tools), launch a side Chrome with the DevTools port:

```bash
cdo chrome
```

This opens a separate Chrome instance with `--remote-debugging-port=9222` and `--user-data-dir=~/.chrome-cdp` so it doesn't conflict with your normal Chrome. Tabs the model opens stay visible in this window — you can watch and interact with them. Re-running `cdo chrome` is safe if the side instance has been closed.

> **Note**: macOS's `open -na "Google Chrome" --args ...` is unreliable when Chrome is already running — LaunchServices treats it as a focus request and discards the flags. `cdo chrome` exec's the binary directly to bypass this.

The first time the model tries to use a cdo tool inside Cowork, Claude Desktop will prompt for permission. Pick **Always allow** — these are local tools running in your own machine.

### Subsequent runs

```bash
cdo launch
```

Fast quit-and-reopen. No Ollama auth required. The proxy + 3 MCP LaunchAgents run via launchd so they're already up. If you closed the side Chrome, run `cdo chrome` again to bring it back.

### What carries over from your default profile

3P mode runs Claude.app against an isolated Electron user-data-dir, so by default *nothing* from your normal Claude profile is visible inside it. To avoid making 3P mode a blank slate, `cdo install` (and the standalone `cdo import-from-default`) copies the static, profile-portable config:

| Imported | Location | Notes |
|---|---|---|
| Installed Claude Extensions (`.dxt`) | `Claude Extensions/` | Filesystem, Figma, iMessage, kapture, etc. — all bring their bundled MCP servers along |
| Per-extension settings | `Claude Extensions Settings/` | `allowed_directories`, etc. (encrypted secrets may need re-auth) |
| Extension install manifest | `extensions-installations.json` | Used by Claude Desktop at startup |
| Local stdio MCP config | `claude_desktop_config.json` | The `mcpServers` block from Developer Settings |

What is **not** imported (deliberate):

- **Electron runtime state** — `Cookies`, `Local State`, `IndexedDB/`, `Session Storage/`, `Cache/`, `*-journal`, `DIPS-wal`. These are bound to the source profile's encryption key and held under file locks; copying them produces a wedged Claude-3p profile. Whitelist, not blacklist — the importer only copies known-safe items.
- **Cloud "Connectors"** (the OAuth-style sidebar entries — Gmail, Drive, Notion, Linear, etc.). These are managed by Anthropic's backend, not stored locally. 3P mode points Claude at your local Ollama gateway, so there is no Anthropic backend to expose them. **Workaround:** find an MCP-server equivalent for the service you need (e.g. Notion MCP, Gmail MCP) and add it via `claude_desktop_config.json` (local stdio) or via the gateway config's `managedMcpServers` (remote http/sse).

The import is **non-destructive** — files already in `Claude-3p/` are skipped, so re-running `cdo install` won't clobber 3p-only customizations. Pass `--overwrite` to `cdo import-from-default` to force-replace.

### Revert

```bash
cdo restore
```

Removes the Claude-3p profile, unloads all 4 LaunchAgents, reopens Claude in default (Anthropic-cloud) mode. Your normal Chrome and `~/.chrome-cdp` profile are left alone — remove `~/.chrome-cdp` manually if you want.

## What works

| Feature | Status | Notes |
|---------|--------|-------|
| Streaming chat | ✅ | Anthropic SSE format |
| Non-streaming chat | ✅ | Folds streaming events into single message |
| System prompts | ✅ | String or text-block list |
| Thinking blocks | ✅ | Qwen3 `<think>`, gpt-oss Harmony, DeepSeek-R1 |
| Native tool calling | ✅ | Anthropic ↔ Ollama protocol translation |
| Anthropic-format errors | ✅ | Typed exception hierarchy → JSON |
| Image input | ✅ | Vision-capable models only |
| PDF documents | ✅ | Rendered per-page via pypdfium2 + text extracted |
| Web search (Cowork) | ✅ | Via cdo-web-mcp + camofox-browser |
| Page fetch (Cowork) | ✅ | Accessibility snapshot |
| Page screenshot (Cowork) | ✅ | Base64 data URL |
| Chrome control (CDP) | ✅ | `cdo chrome` to launch; 6 tools; tabs stay open + reuse on same URL |
| macOS automation | ✅ | Safe-mode allowlist (10 tools); no file paths, no arbitrary AppleScript |
| Arbitrary AppleScript / keystroke injection | ❌ | Gated by `CDO_MAC_MCP_DANGER_MODE=1` (not yet exposed) |
| Auto-detect new vision/tool models | ✅ | `families.vision` / `families.tools` config |

## CLI reference

```
cdo install --launch          # one-time bootstrap; needs OLLAMA_API_KEY; auto-imports default-profile connectors
cdo install --no-import-default   # … same, but skip the connector import
cdo import-from-default       # backfill connectors from default profile (no full reinstall)
cdo import-from-default --overwrite   # … and replace any existing 3p copies
cdo launch                    # fast quit-and-reopen Claude in 3P mode
cdo restore                   # remove Claude-3p; reopen in default mode
cdo chrome                    # launch side Chrome with --remote-debugging-port=9222
cdo serve                     # run the proxy in foreground (LaunchAgent runs this)
cdo doctor                    # diagnose: Ollama up? all 3 MCPs up? Chrome :9222? bootstrapped?
cdo models                    # list configured aliases → ollama tags
cdo logs / -f                 # tail proxy log
cdo config show               # print effective config
cdo --version                 # version info
cdo-web-mcp                   # camofox-backed web tools (LaunchAgent runs this)
cdo-chrome-mcp                # CDP-backed Chrome tools  (LaunchAgent runs this)
cdo-mac-mcp                   # osascript-backed macOS tools (LaunchAgent runs this)
```

## Available tools

The three MCP servers expose **20+ tools** to Claude Desktop:

**`cdo-web-mcp`** (camofox / DuckDuckGo)
: `web_search`, `fetch_page`, `screenshot`

**`cdo-chrome-mcp`** (Chrome via CDP — launch via `cdo chrome`)
: `chrome_navigate`, `chrome_screenshot`, `chrome_evaluate`, `chrome_list_tabs`, `chrome_open_tab`, `chrome_close_tab`. Tabs stay open after each call. Calls against the same URL reuse the existing tab instead of opening duplicates.

**`cdo-mac-mcp`** (osascript / pbcopy / open / say / pmset / system_profiler — safe-mode allowlist)
: `mac_clipboard_read`, `mac_clipboard_write`, `mac_notification`, `mac_open_app`, `mac_open_url` (http(s) only, no loopback / link-local), `mac_list_running_apps`, `mac_get_frontmost_app`, `mac_say`, `mac_battery_status`, `mac_screen_info`

## Configuration

Optional `~/.config/cdo/config.yaml`:

```yaml
aliases:
  claude-opus-4-7:   qwen3:32b           # any Anthropic name → any Ollama tag
  claude-sonnet-4-6: qwen3:14b
  claude-haiku-4-5:  gemma3:12b

default_model: qwen3:14b   # fallback for unknown aliases

# Extend the heuristic when Ollama's /api/show doesn't list capabilities
# (Ollama < 0.4 or models with stale metadata)
families:
  vision:
    - bakllava
    - internvl
  tools:
    - mistral-small
```

Built-in vision/tool family lists are always honored; your config only *adds* to them, so a typo can't break detection of a built-in family.

## Documentation

- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — how the pieces fit, request flow, process model
- **[docs/INTERNALS.md](docs/INTERNALS.md)** — Claude Desktop schema discoveries from reverse-engineering `app.asar`
- **[docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)** — common issues and how to fix them
- **[docs/SMOKE_TEST.md](docs/SMOKE_TEST.md)** — manual test checklist
- **[CHANGELOG.md](CHANGELOG.md)** — version history
- **[CONTRIBUTING.md](CONTRIBUTING.md)** — how to contribute

## How it works (architecture quick-tour)

1. **Claude Desktop runs in 3P mode** pointed at `~/Library/Application Support/Claude-3p/`. Its enterprise config (`configLibrary/<UUID>.json`) sets `inferenceProvider: "gateway"` + `inferenceGatewayBaseUrl: http://127.0.0.1:4000` and registers our 3 MCP servers in `managedMcpServers`.

2. **The cdo proxy** (`:4000`) translates Anthropic Messages API ↔ Ollama `/api/chat`. It also injects a small "deployment note" system message that tells the model the Anthropic Cloud `tabs_context_mcp` / "Claude in Chrome" tools are NOT installed and to use the local MCP tools instead. Without this nudge, local models trained on Anthropic-style prompts reach for the Cloud-only tools first and waste 1-2 turns hitting "extension isn't connected" errors.

3. **Three MCP SSE servers** run as LaunchAgents:
    - `cdo-web-mcp` (`:9378`) — `web_search`, `fetch_page`, `screenshot` via [camofox-browser](https://github.com/jo-inc/camofox-browser)
    - `cdo-chrome-mcp` (`:9379`) — `chrome_navigate` & friends via Chrome DevTools Protocol on `:9222` (your real Chrome, started by `cdo chrome`)
    - `cdo-mac-mcp` (`:9380`) — clipboard, notifications, app launch, etc. via osascript / pbcopy / open. Safe-mode allowlist; arbitrary AppleScript is gated behind a future `CDO_MAC_MCP_DANGER_MODE=1` flag.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full request flow + process model and [docs/INTERNALS.md](docs/INTERNALS.md) for the Claude Desktop schema discoveries from reverse-engineering `app.asar`.

## Troubleshooting

If something doesn't work, the right starting point is `cdo doctor` — see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for the field guide. Most common issues:

- **Cowork shows "Claude in Chrome isn't connected"** before falling back to cdo-chrome — the Tier-B prompt injection should prevent this in v0.4.0+. If you still see it on first install, run `cdo launch` to restart Claude with fresh MCP sessions.
- **`chrome_navigate` returns empty** — Chrome isn't running with `--remote-debugging-port=9222`. Run `cdo chrome` and verify with `curl localhost:9222/json/version`.
- **Permission prompts in Claude Desktop for every tool call** — click **Always allow** in the dialog. The prompts are Claude Desktop's safety UI; they only fire once per tool per session unless you reset.

## Limitations

- **macOS only** for the installer. The proxy and MCP servers are platform-portable (Python + FastAPI + httpx + Pillow + pypdfium2 + websockets) — only the Claude.app lifecycle bits and `cdo chrome` are macOS-specific.
- **`web_search_20250305` and other Anthropic server-side tools** (bash, text_editor, computer_use) — silently dropped at the proxy. Cowork instead uses cdo-web-mcp for web access; the others have no local equivalent.
- **Cowork "Used Claude in Chrome"** — Cowork's Chrome connector is an Anthropic Cloud feature and won't work in 3P mode. Use cdo-chrome (real Chrome via CDP) or cdo-web-mcp (camofox) instead. The Tier-B injection (v0.4+) helps the model pick local tools first.
- **Cloud Connectors don't transfer** — the OAuth-style sidebar Connectors (Gmail, Drive, Notion, Linear, etc.) are Anthropic-backend-managed and have no local equivalent in 3P mode. `cdo install` imports your local-only connectors (Claude Extensions + `claude_desktop_config.json` MCP servers); for cloud-style integrations you'll need a corresponding MCP server registered in `claude_desktop_config.json` or via `managedMcpServers`. See [What carries over from your default profile](#what-carries-over-from-your-default-profile).
- **Model picker requires properly-shaped models** — your aliases must use names Claude Desktop recognizes (`claude-opus-4-7`, `claude-sonnet-4-6`, `claude-haiku-4-5`, etc.) or Claude rejects them as "not usable" and falls back to Cloud.

## License

Apache 2.0 — see [LICENSE](LICENSE).

## Acknowledgments

- [camofox-browser](https://github.com/jo-inc/camofox-browser) by Jo Inc — the fingerprint-spoofed browser that makes real web access work for local agents
- [Ollama](https://ollama.com) — for `ollama launch claude-desktop` (which we depend on for one-time bootstrap) and for being a great local-model runtime
- [FastMCP](https://github.com/modelcontextprotocol/python-sdk) — the official Python MCP SDK powers `cdo-web-mcp`
- The Anthropic Claude Desktop team — your `app.asar` was a generous (if unintentional) documentation source
