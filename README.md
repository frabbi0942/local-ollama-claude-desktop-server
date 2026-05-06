# claude-desktop-ollama (`cdo`)

Run Claude Desktop on local Ollama models.

> **Status: Plan A alpha.** The proxy works end-to-end (text, streaming,
> thinking blocks, tool calling). Vision/PDF and the polished `cdo install`
> CLI come in Plans B and C — for now you wire it up manually.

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
uvicorn cdo.server:app --host 127.0.0.1 --port 4000
```

Verify:

```bash
curl http://127.0.0.1:4000/healthz
# {"status":"ok"}

curl http://127.0.0.1:4000/v1/models
# {"data":[...installed Ollama models...]}
```

## Test from Claude Desktop (Plan A — manual setup)

1. **Configure aliases.** Create `~/.config/cdo/config.yaml`:

   ```yaml
   aliases:
     claude-opus-4-7: qwen3:32b
   default_model: qwen3:32b
   ```

2. **Restart the proxy** to pick up the config.

3. **Point Claude Desktop at it.** Use Ollama's launcher and patch the
   gateway URL afterwards (until Plan C automates this):

   ```bash
   ollama launch claude-desktop --config
   python3 -c "
   import json, os
   p = os.path.expanduser('~/Library/Application Support/Claude-3p/configLibrary/00000000-0000-4000-8000-000000000114.json')
   json.dump({
     'inferenceProvider': 'gateway',
     'inferenceGatewayBaseUrl': 'http://127.0.0.1:4000',
     'inferenceGatewayApiKey': 'cdo',
     'disableDeploymentModeChooser': True,
   }, open(p, 'w'), indent=2)
   "
   open -a Claude
   ```

4. **Smoke test** via the checklist in `docs/SMOKE_TEST.md`.

## What works (Plan A + B)

- [x] Streaming chat
- [x] Non-streaming chat
- [x] System prompts
- [x] Thinking blocks (Qwen3, gpt-oss Harmony, DeepSeek-R1)
- [x] Native tool calling (Anthropic ↔ Ollama)
- [x] Anthropic-format error responses
- [x] Image input (base64 and URL sources) — vision-capable models only
- [x] PDF documents — rendered per-page + text extracted

## What's coming

- Plan C: `cdo install / restore / doctor / launch / models / logs / config` CLI
