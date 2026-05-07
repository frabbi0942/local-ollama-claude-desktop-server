# cdo — Claude Desktop on Local Ollama

> **Open-source replacement for Ollama's gated cloud-only `ollama launch claude-desktop` feature.** Run Claude Desktop (including Cowork, with real web search) entirely on your local Ollama models.

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
![Status: v0.3.0 alpha](https://img.shields.io/badge/Status-v0.3.0_alpha-orange)
![Tests: 278 passing](https://img.shields.io/badge/Tests-278_passing-brightgreen)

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
4. Installs LaunchAgents for `cdo serve` (the proxy) and `cdo-web-mcp` (the web tools server)
5. Reopens Claude.app pointed at the 3P profile

`cdo doctor` verifies everything is healthy.

### Subsequent runs

```bash
cdo launch
```

Fast quit-and-reopen. No Ollama auth required. The proxy + web-MCP run via LaunchAgent so they're already up.

### Revert

```bash
cdo restore
```

Removes the Claude-3p profile, unloads both LaunchAgents, reopens Claude in default (Anthropic-cloud) mode.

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
| Chrome control (CDP) | ✅ | Start Chrome with `--remote-debugging-port=9222`; 7 tools |
| macOS automation | ✅ | Safe-mode allowlist (10 tools); no file paths, no arbitrary AppleScript |
| Arbitrary AppleScript / keystroke injection | ❌ | Gated by `CDO_MAC_MCP_DANGER_MODE=1` (not yet exposed) |
| Auto-detect new vision/tool models | ✅ | `families.vision` / `families.tools` config |

## CLI reference

```
cdo install --launch    # one-time bootstrap; needs OLLAMA_API_KEY
cdo launch              # fast quit-and-reopen Claude in 3P mode
cdo restore             # remove Claude-3p; reopen in default mode
cdo serve               # run the proxy in foreground (LaunchAgent runs this)
cdo doctor              # diagnose: Ollama up? proxy up? config valid? bootstrapped?
cdo models              # list configured aliases → ollama tags
cdo logs / -f           # tail proxy log
cdo config show         # print effective config
cdo --version           # version info
cdo-web-mcp             # camofox-backed web tools (LaunchAgent runs this)
cdo-chrome-mcp          # CDP-backed Chrome tools  (LaunchAgent runs this)
cdo-mac-mcp             # osascript-backed macOS tools (LaunchAgent runs this)
```

## Available tools

The three MCP servers expose **20+ tools** to Claude Desktop:

**`cdo-web-mcp`** (camofox / DuckDuckGo)
: `web_search`, `fetch_page`, `screenshot`

**`cdo-chrome-mcp`** (your real Chrome via CDP — start with `--remote-debugging-port=9222`)
: `chrome_navigate`, `chrome_get_dom`, `chrome_screenshot`, `chrome_evaluate`, `chrome_list_tabs`, `chrome_open_tab`, `chrome_close_tab`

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

## Limitations

- **macOS only** for the installer. The proxy and web-MCP server are platform-portable (FastAPI + httpx + Pillow + pypdfium2) — only the Claude.app lifecycle bits are macOS-specific.
- **`web_search_20250305` and other Anthropic server-side tools** (bash, text_editor, computer_use) — silently dropped at the proxy. Cowork instead uses cdo-web-mcp for web access; the others have no local equivalent.
- **Cowork "Used Claude in Chrome"** — Cowork's Chrome connector is an Anthropic Cloud feature and won't work in 3P mode. Use camofox via cdo-web-mcp for browser actions.
- **Model picker requires properly-shaped models** — your aliases must use names Claude Desktop recognizes (`claude-opus-4-7`, `claude-sonnet-4-6`, `claude-haiku-4-5`, etc.) or Claude rejects them as "not usable" and falls back to Cloud.

## License

Apache 2.0 — see [LICENSE](LICENSE).

## Acknowledgments

- [camofox-browser](https://github.com/jo-inc/camofox-browser) by Jo Inc — the fingerprint-spoofed browser that makes real web access work for local agents
- [Ollama](https://ollama.com) — for `ollama launch claude-desktop` (which we depend on for one-time bootstrap) and for being a great local-model runtime
- [FastMCP](https://github.com/modelcontextprotocol/python-sdk) — the official Python MCP SDK powers `cdo-web-mcp`
- The Anthropic Claude Desktop team — your `app.asar` was a generous (if unintentional) documentation source
