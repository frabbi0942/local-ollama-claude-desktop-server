# cdo — Claude Desktop on Local Ollama

> **Open-source replacement for Ollama's gated cloud-only `ollama launch claude-desktop` feature.** Run Claude Desktop (including Cowork, with real web search) entirely on your local Ollama models.

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
![Status: v0.5.0 alpha](https://img.shields.io/badge/Status-v0.5.0_alpha-orange)
![Tests: 201 passing](https://img.shields.io/badge/Tests-201_passing-brightgreen)

## What you get

- **Full Claude Desktop UX** — chat, Cowork agent sessions, tool calling, vision, PDF documents — all routing inference to your local Ollama models instead of Anthropic's cloud.
- **Real web search inside Cowork**, powered by [camofox-browser](https://github.com/jo-inc/camofox-browser) (a fingerprint-spoofed Firefox built for AI agents). Not an LLM hallucination of search results — actual DuckDuckGo HTML scraped through a real browser.
- **Your existing Claude Extensions carry over** — `cdo install` copies `Claude Extensions/` and `claude_desktop_config.json` from your default Claude profile into the 3P profile. So Filesystem, Figma, iMessage, **Anthropic's official "Control Chrome"**, **Anthropic's official "Control Your Mac"**, and any local stdio MCP servers you've added all keep working in 3P mode (see [What carries over from your default profile](#what-carries-over-from-your-default-profile)).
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
   └──Claude Extensions (.dxt) imported from your default profile
        ├── "Control Chrome" (Anthropic) — drives your real Chrome
        ├── "Control Your Mac" (Anthropic) — clipboard / open / etc.
        ├── Filesystem, Figma, iMessage, … (whatever you've installed)
        └── any local stdio MCP server in claude_desktop_config.json
```

No telemetry to Anthropic for inference, no Ollama Cloud subscription, no Anthropic API key burn. Chrome and Mac control are provided by Anthropic's official extensions — install them once in your default Claude profile (Settings → Extensions) and `cdo install` mirrors them into the 3P profile.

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
5. Installs **two** LaunchAgents: `cdo serve` (proxy), `cdo-web-mcp` (camofox web tools)
6. Reopens Claude.app pointed at the 3P profile

`cdo doctor` verifies everything is healthy — should show ✓ marks for Ollama, the cdo-web-mcp server, and bootstrap state.

### Chrome and Mac control (recommended)

Install Anthropic's official **"Control Chrome"** and **"Control Your Mac"** extensions in your *default* Claude profile (Settings → Extensions → search and install). On the next `cdo install` (or `cdo import-from-default`), they get copied into the 3P profile and become available in 3P mode.

These two extensions cover everything the v0.4-era `cdo-chrome-mcp` and `cdo-mac-mcp` did — DOM extraction, screenshotting, JS evaluation, clipboard, notifications, opening apps, etc. — and they're maintained by Anthropic, so they stay in sync with the rest of the Claude Desktop UX.

> If you previously installed cdo v0.4 and have the legacy `com.cdo.chrome-mcp` / `com.cdo.mac-mcp` LaunchAgents loaded, `cdo restore` cleans them up automatically.

The first time the model uses one of these extensions inside Cowork, Claude Desktop will prompt for permission. Pick **Always allow** — these run in your own machine.

### Subsequent runs

```bash
cdo launch
```

Fast quit-and-reopen. No Ollama auth required. The proxy + cdo-web-mcp run via launchd so they're already up.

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

Removes the Claude-3p profile, unloads the cdo proxy + cdo-web-mcp LaunchAgents, and (best-effort) cleans up the legacy v0.4 `com.cdo.chrome-mcp` / `com.cdo.mac-mcp` agents if they exist. Reopens Claude in default (Anthropic-cloud) mode.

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
| Chrome control | ✅ | Anthropic's "Control Chrome" extension (auto-imported from default profile) |
| macOS automation | ✅ | Anthropic's "Control Your Mac" extension (auto-imported from default profile) |
| Default-profile connector import | ✅ | `cdo install` mirrors `Claude Extensions/` and `claude_desktop_config.json` into 3P |
| Auto-detect new vision/tool models | ✅ | `families.vision` / `families.tools` config |

## CLI reference

```
cdo install --launch                  # one-time bootstrap; needs OLLAMA_API_KEY; auto-imports default-profile connectors
cdo install --no-import-default       # … same, but skip the connector import
cdo import-from-default               # backfill connectors from default profile (no full reinstall)
cdo import-from-default --overwrite   # … and replace any existing 3p copies
cdo launch                            # fast quit-and-reopen Claude in 3P mode
cdo restore                           # remove Claude-3p; reopen in default mode
cdo serve                             # run the proxy in foreground (LaunchAgent runs this)
cdo doctor                            # diagnose: Ollama up? cdo-web-mcp up? bootstrapped?
cdo models                            # list configured aliases → ollama tags
cdo logs / -f                         # tail proxy log
cdo config show                       # print effective config
cdo --version                         # version info
cdo-web-mcp                           # camofox-backed web tools (LaunchAgent runs this)
```

## Available tools

**`cdo-web-mcp`** (camofox / DuckDuckGo) — the only MCP server cdo ships:
: `web_search`, `fetch_page`, `screenshot`

For Chrome and macOS control, install Anthropic's official extensions in your *default* Claude profile (Settings → Extensions). They get copied into the 3P profile by `cdo install`:

- **Control Chrome** (Anthropic) — drives your real Chrome (DOM, screenshots, JS evaluation, tab management)
- **Control Your Mac** (Anthropic) — clipboard, notifications, open apps/URLs, frontmost app, etc.

Any other Claude Extensions you've installed (Filesystem, Figma, iMessage, …) and any local stdio MCP servers in `claude_desktop_config.json` come along too.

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

1. **Claude Desktop runs in 3P mode** pointed at `~/Library/Application Support/Claude-3p/`. Its enterprise config (`configLibrary/<UUID>.json`) sets `inferenceProvider: "gateway"` + `inferenceGatewayBaseUrl: http://127.0.0.1:4000` and registers `cdo-web` in `managedMcpServers`.

2. **The cdo proxy** (`:4000`) translates Anthropic Messages API ↔ Ollama `/api/chat`. It also injects a small "deployment note" system message that tells the model the Anthropic Cloud `tabs_context_mcp` / "Claude in Chrome" tools are NOT installed and to use whichever extension tools its tools list actually contains. Without this nudge, local models trained on Anthropic-style prompts reach for the Cloud-only tools first and waste 1-2 turns hitting "extension isn't connected" errors.

3. **One MCP SSE server** runs as a LaunchAgent:
    - `cdo-web-mcp` (`:9378`) — `web_search`, `fetch_page`, `screenshot` via [camofox-browser](https://github.com/jo-inc/camofox-browser)

4. **Claude Extensions** (`.dxt` bundles) imported from your default profile run as in-process Node subprocesses spawned by Claude Desktop itself. The most relevant ones for 3P mode:
    - **Control Chrome** (Anthropic) — drives your real Chrome
    - **Control Your Mac** (Anthropic) — clipboard, notifications, app launch, etc.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for full request flow + process model and [docs/INTERNALS.md](docs/INTERNALS.md) for the Claude Desktop schema discoveries from reverse-engineering `app.asar`.

## Troubleshooting

If something doesn't work, the right starting point is `cdo doctor` — see [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for the field guide. Most common issues:

- **Cowork shows "Claude in Chrome isn't connected"** — the Tier-B prompt injection should redirect the model to whatever Chrome-Control tools are in its tools list. If you don't have the "Control Chrome" extension installed, install it in your default Claude profile (Settings → Extensions) and run `cdo import-from-default` to mirror it into 3P.
- **Chrome / Mac control tools don't appear in Claude** — the official extensions weren't imported. Confirm they're installed in your default profile, then run `cdo import-from-default` (and restart Claude with `cdo launch`).
- **Permission prompts in Claude Desktop for every tool call** — click **Always allow** in the dialog. The prompts are Claude Desktop's safety UI; they only fire once per tool per session unless you reset.

## Limitations

- **macOS only** for the installer. The proxy and `cdo-web-mcp` are platform-portable (Python + FastAPI + httpx + Pillow + pypdfium2) — only the Claude.app lifecycle bits in `cdo install` are macOS-specific.
- **`web_search_20250305` and other Anthropic server-side tools** (bash, text_editor, computer_use) — silently dropped at the proxy. Cowork instead uses cdo-web-mcp for web access; the others have no local equivalent.
- **Cowork "Used Claude in Chrome"** — Cowork's bundled Chrome connector is an Anthropic Cloud feature and won't work in 3P mode. Install the official "Control Chrome" extension instead (it works in 3P after `cdo install` imports it). The Tier-B injection helps the model pick the right tool from its list.
- **Cloud Connectors don't transfer** — the OAuth-style sidebar Connectors (Gmail, Drive, Notion, Linear, etc.) are Anthropic-backend-managed and have no local equivalent in 3P mode. `cdo install` imports your local-only connectors (Claude Extensions + `claude_desktop_config.json` MCP servers); for cloud-style integrations you'll need a corresponding MCP server registered in `claude_desktop_config.json` or via `managedMcpServers`. See [What carries over from your default profile](#what-carries-over-from-your-default-profile).
- **Model picker requires properly-shaped models** — your aliases must use names Claude Desktop recognizes (`claude-opus-4-7`, `claude-sonnet-4-6`, `claude-haiku-4-5`, etc.) or Claude rejects them as "not usable" and falls back to Cloud.

## License

Apache 2.0 — see [LICENSE](LICENSE).

## Acknowledgments

- [camofox-browser](https://github.com/jo-inc/camofox-browser) by Jo Inc — the fingerprint-spoofed browser that makes real web access work for local agents
- [Ollama](https://ollama.com) — for `ollama launch claude-desktop` (which we depend on for one-time bootstrap) and for being a great local-model runtime
- [FastMCP](https://github.com/modelcontextprotocol/python-sdk) — the official Python MCP SDK powers `cdo-web-mcp`
- The Anthropic Claude Desktop team — your `app.asar` was a generous (if unintentional) documentation source
