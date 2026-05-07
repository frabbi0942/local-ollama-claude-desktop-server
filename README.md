# claude-desktop-ollama (`cdo`)

Run Claude Desktop on local Ollama models.

> **Status: v0.1.3 alpha.** All planned features ship: streaming chat,
> thinking blocks, tool calling, vision, PDF, web search via camofox,
> and a one-command installer.

## Prerequisites

- Python 3.11+ and [`uv`](https://docs.astral.sh/uv/) (`brew install uv`)
- [Ollama](https://ollama.com) running on `http://127.0.0.1:11434`
- At least one Ollama model that supports tools (e.g. `ollama pull qwen3:32b`)
- A vision-capable Ollama model if you'll use images/PDFs (e.g. `ollama pull gemma3:12b` or `qwen3-vl:32b`)
- An Ollama account / API key for the **one-time** Claude Desktop bootstrap. Get one at <https://ollama.com/settings/keys>. After bootstrap, all routine restarts work offline.

## Install

```bash
git clone <this repo>
cd local-ollama-claude-desktop-server
uv tool install --editable .
```

`uv tool install` puts `cdo` on your PATH at `~/.local/bin/cdo` (works for the LaunchAgent path stability). Use `--editable` if you intend to hack on the source.

## First run (bootstrap)

Bootstrap is needed **once per machine**. It puts Claude.app into 3P mode pointed at the local proxy, and installs the LaunchAgent so the proxy starts at login.

```bash
export OLLAMA_API_KEY="sk-...your-ollama-key..."
cdo install --launch
```

After this:

- `cdo doctor` reports green (and confirms the 3P profile is bootstrapped)
- The proxy auto-starts at login via LaunchAgent
- Claude.app shows your local Ollama models in the dropdown

## Subsequent runs (no Ollama account needed)

After the one-time bootstrap, just relaunch Claude in 3P mode whenever:

```bash
cdo launch
```

This is a fast quit-and-reopen against the cached `Claude-3p` profile. No Ollama auth, no config rewrite. If you ever delete the profile, re-run `cdo install --launch` to bootstrap again.

## Revert

```bash
cdo restore
```

Removes the Claude-3p profile, unloads the LaunchAgent, and reopens Claude.app in its default (Anthropic-cloud) mode.

## Diagnostics

```bash
cdo doctor      # is everything healthy?
cdo logs -f     # follow proxy log
cdo models      # list configured aliases
cdo config show # print effective config
```

## Manual setup (no installer)

If you'd rather not use `cdo install`:

```bash
cdo serve &  # leave running
# Then point Claude Desktop at the proxy yourself:
# 1. ollama launch claude-desktop          # writes Claude-3p config (wrong URL)
# 2. python3 -c "import json; json.dump({...}, open(...,'w'))"  # patch URL
# 3. Quit + reopen Claude in 3P mode
```

Full manual recipe is the original setup file in `~/Desktop/claude-local-ollama-setup.md`.

## What works (Plan A + B)

- [x] Streaming chat
- [x] Non-streaming chat
- [x] System prompts
- [x] Thinking blocks (Qwen3, gpt-oss Harmony, DeepSeek-R1)
- [x] Native tool calling (Anthropic ↔ Ollama)
- [x] Anthropic-format error responses
- [x] Image input (base64 and URL sources) — vision-capable models only
- [x] PDF documents — rendered per-page + text extracted
- [x] User-extensible model family lists (`families.vision` / `families.tools` in config.yaml) for capability detection on models cdo doesn't know about yet

## Web search via cdo-web-mcp

After install, the local model can search the web through camofox-browser. One-time setup:

1. Clone and start [camofox-browser](https://github.com/jo-inc/camofox-browser):
   ```bash
   git clone https://github.com/jo-inc/camofox-browser
   cd camofox-browser
   npm install && npm start
   ```
   This starts a fingerprint-spoofing Firefox at `localhost:9377`.

2. Re-run `cdo install --launch` (or quit + reopen Claude). The installer auto-registers `cdo-web-mcp` in Claude-3p's MCP config.

3. In Claude Desktop, ask "search the web for ..." — the model will call `web_search` via MCP, camofox handles the browsing, results stream back.

The MCP server is launched on demand by Claude Desktop. You don't run `cdo-web-mcp` directly.

### Tools provided

- `web_search(query, max_results)` — DuckDuckGo search results
- `fetch_page(url)` — accessibility snapshot of any URL
- `screenshot(url)` — PNG of any URL as a base64 data URL

## Adding support for new models

When Ollama ships a new vision or tool-capable model that cdo doesn't recognize on the heuristic fallback path (older Ollama versions, or models without `capabilities` metadata), you can extend the recognized family list in `~/.config/cdo/config.yaml`:

```yaml
families:
  vision:
    - bakllava       # adds bakllava:* as vision-capable
    - internvl       # adds internvl:* as vision-capable
  tools:
    - mistral-small  # adds mistral-small:* as tool-capable
```

Built-in lists are always honored — your config only *adds* to them, so a typo here can never break detection of a built-in family.
