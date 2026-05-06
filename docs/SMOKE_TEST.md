# Manual smoke test (Plan A)

Run after a clean `pytest` pass to verify the proxy works against a real
Claude Desktop + Ollama setup.

## Prerequisites

- Ollama running with at least one tool-capable model installed
  (e.g. `qwen3:32b`)
- `~/.config/cdo/config.yaml` aliases the model to `claude-opus-4-7`
- Proxy running: `uvicorn cdo.server:app --port 4000`
- Claude Desktop pointed at `http://127.0.0.1:4000` (see README)

## Cases

### 1. Plain chat
- Open Claude Desktop. Send: "Tell me a one-sentence joke."
- **Pass:** A single sentence streams in. No `<|im_start|>` or other
  template tokens visible.

### 2. Thinking block
- Send: "Think step by step: what's 17 × 24?"
- **Pass:** A collapsed "Thinking" UI appears, expands to show reasoning.
  The final answer (408) is in the main message body, separate from the
  thinking content.

### 3. Tool calling round trip
- Configure an MCP server in Claude Desktop (filesystem is easiest).
- Send: "List the files in my home directory."
- **Pass:** Claude calls the tool. The result comes back. Claude then
  produces a final summary message.

### 4. Errors render cleanly
- Stop Ollama (`pkill ollama`).
- Send any message in Claude Desktop.
- **Pass:** Claude Desktop shows a clear error mentioning that Ollama is
  not reachable. (Not a generic "couldn't load configuration" toast.)

### 5. Model not installed
- In `~/.config/cdo/config.yaml`, alias `claude-opus-4-7: qwen99:bogus`.
- Restart proxy. Send a message.
- **Pass:** Claude Desktop shows: "Model 'qwen99:bogus' is not installed.
  Run: ollama pull qwen99:bogus"

### 6. Cancellation
- Send a long-completion message ("Write me a 5000 word essay...").
- Hit the stop button in Claude Desktop mid-response.
- **Pass:** Generation stops within ~1s. No further tokens appear after
  the stop. `ps aux | grep ollama` shows the model is no longer producing.

### 7. Image input
- Map a vision-capable model: `cdo` config aliases `claude-opus-4-7` to `gemma3:12b`.
- In Claude Desktop, paste a screenshot and ask "what's in this image?"
- **Pass:** Claude describes the contents accurately. No "image content blocks not supported" error.

### 8. PDF input
- With same vision-capable mapping.
- Drop a 1-2 page PDF into Claude Desktop and ask "summarize this document."
- **Pass:** Claude reads the PDF and returns a coherent summary referencing actual content.

### 9. Vision-incapable model rejection
- Map `claude-opus-4-7` to `qwen3:32b` (not vision-capable).
- Try sending an image.
- **Pass:** Clean error: "Model 'qwen3:32b' (alias 'claude-opus-4-7') does not support images. Map the alias to a vision-capable model: cdo models set claude-opus-4-7 <vision-capable-model>"

### 10. Install / restore round trip
- Run `cdo install --no-launch` (writes config, installs LaunchAgent, doesn't open Claude).
- `cdo doctor` should now show all green.
- Run `cdo restore`.
- Verify `~/Library/Application Support/Claude-3p/` is gone and `~/Library/LaunchAgents/com.cdo.proxy.plist` is gone.

### 11. Doctor catches misconfigurations
- Set an alias to a non-existent model: `cdo models set claude-opus-4-7 missing:tag`.
- Run `cdo doctor`.
- **Pass:** Doctor reports the alias as broken with the exact `ollama pull` command.
