# claude-desktop-ollama (`cdo`)

Run Claude Desktop on local Ollama models.

> **Status: v0.1 alpha.** All planned features ship: streaming chat,
> thinking blocks, tool calling, vision, PDF, and a one-command installer.

## Prerequisites

- Python 3.11+
- [Ollama](https://ollama.com) running on `http://127.0.0.1:11434`
- At least one Ollama model that supports tools (recommended:
  `ollama pull qwen3:32b`)
- A vision-capable Ollama model if you'll use images/PDFs (recommended:
  `ollama pull gemma3:12b` or `ollama pull qwen3-vl:32b`)

## Install

```bash
git clone <this repo>
cd local-ollama-claude-desktop-server
uv venv && source .venv/bin/activate
uv pip install -e ".[dev]"
```

## Run

```bash
cdo install --launch
```

That's it. `install` writes the Claude-3p gateway config, installs a
LaunchAgent so the proxy starts at login, points Claude.app at the
alternate profile, and opens Claude.app in 3P mode.

To verify:

```bash
cdo doctor
```

To revert:

```bash
cdo restore
```

## Manual setup (only if you don't want the installer)

```bash
cdo serve &  # foreground
# Then patch ~/Library/Application Support/Claude-3p/configLibrary/...
# manually as documented in docs/MANUAL_SETUP.md
```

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
