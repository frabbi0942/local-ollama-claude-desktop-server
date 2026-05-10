# Troubleshooting

A field guide for the most common ways this can fail. Most issues fall into one of three buckets: **3P mode isn't activating**, **the MCP web server isn't being seen**, or **the model picker is empty**.

The single most useful command at any point:

```bash
cdo doctor
```

Then look at logs (in this priority order):

```bash
tail -50 ~/Library/Logs/Claude/main.log    | grep '\[custom-3p\]'
tail -50 ~/Library/Logs/Claude/main.log    | grep -i 'mcp\|gateway\|inference'
tail -50 ~/Library/Logs/cdo/cdo.log        # proxy
tail -50 ~/Library/Logs/cdo/web-mcp.log    # MCP server
```

(Logs land in `~/Library/Logs/Claude/`, not `~/Library/Logs/Claude-3p/`, even when you launched Claude with `--user-data-dir=Claude-3p`. Electron derives log path from app name, not user-data-dir.)

---

## "I see my MAX plan in Claude — 3P mode isn't on"

**Symptom:** Claude Desktop shows your Anthropic billing/account, polished cloud-quality responses, no `[custom-3p]` log lines from this launch.

**Diagnosis:** Most common cause is the `_meta.json` schema. Check:

```bash
cat ~/Library/Application\ Support/Claude-3p/configLibrary/_meta.json
```

It must look like:

```json
{"appliedId": "00000000-0000-4000-8000-000000000114"}
```

NOT like `{"entries": [...]}`. If it's the wrong shape, Claude can't find your gateway config and silently falls back to Anthropic Cloud. Fix:

```bash
echo '{"appliedId": "00000000-0000-4000-8000-000000000114"}' \
  > ~/Library/Application\ Support/Claude-3p/configLibrary/_meta.json
```

Then quit Claude completely (`pkill -9 -f Claude`) and reopen via `cdo launch`.

**Other causes worth checking:**

1. **Claude.app updated and changed the schema.** Check `app.asar` (see [INTERNALS.md](INTERNALS.md) — search for `appliedId` or `[custom-3p]`).
2. **Bootstrap was never completed.** `Claude-3p/Local State` should exist. If not:
   ```bash
   export OLLAMA_API_KEY="sk-..."
   cdo install --launch
   ```
3. **`disableDeploymentModeChooser` got removed from your gateway config.** It must be `true`.

---

## "Cowork shows my MAX plan label even after fixing 3P mode"

**Diagnosis:** The label is just Claude Desktop's billing/account display. It's NOT a 3P-mode indicator.

The real test:

```bash
grep '\[custom-3p\] 3P mode active' ~/Library/Logs/Claude/main.log | tail -1
```

If you see this from a recent timestamp, 3P mode IS on regardless of the UI label. To verify inference is hitting cdo:

```bash
tail -f ~/Library/Logs/cdo/cdo.log
```

Then send a message in Claude. You should see `POST /v1/messages?beta=true HTTP/1.1" 200 OK` in real time.

---

## "Web search not working in Cowork"

The flow has many possible failure points. Verify each:

### 1. Is camofox running?

```bash
curl -sS http://localhost:9377/health
```

Expected: `{"ok":true,"engine":"camoufox","browserConnected":true,...}`

If not running, start it:
```bash
cd /path/to/camofox-browser && npm start
```

### 2. Is cdo-web-mcp running?

```bash
curl -sS -i http://127.0.0.1:9378/sse | head -5
launchctl list | grep com.cdo.web-mcp
```

Expected: `HTTP/1.1 200 OK` with `content-type: text/event-stream`, and one launchctl entry. If not:
```bash
launchctl load -w ~/Library/LaunchAgents/com.cdo.web-mcp.plist
```

### 3. Is cdo-web registered with Claude?

```bash
grep mcpServerCount ~/Library/Logs/Claude/main.log | tail -3
```

Expected: `mcpServerCount: 1` (or higher if you've added other MCP servers). If `0`, Claude isn't seeing our entry. Check the gateway config:

```bash
cat ~/Library/Application\ Support/Claude-3p/configLibrary/00000000-0000-4000-8000-000000000114.json
```

Must contain a `managedMcpServers` array (NOT `mcpServers`):

```json
{
  ...
  "managedMcpServers": [{
    "name": "cdo-web",
    "url": "http://127.0.0.1:9378/sse",
    "transport": "sse"
  }]
}
```

If wrong, re-run `cdo install --launch` (no Ollama auth needed if profile is already bootstrapped).

### 4. Did Claude actually call our tool?

```bash
tail -f ~/Library/Logs/cdo/web-mcp.log
```

Then ask Claude to search. You should see `POST /messages/?session_id=...` lines flowing in real time. If you don't, Cowork didn't dispatch a tool call — the model didn't decide to use `web_search`. Some local models (especially smaller / less-tool-trained ones) hallucinate tool failures rather than call tools. Try:

- A larger / more tool-capable model (`qwen3:32b` is reliable)
- Explicit "use the web_search tool" in your prompt
- Check `cdo doctor` for "model is not tool-capable" warnings

---

## "Claude crashes on launch immediately after install"

**Symptom:** `cdo install --launch` runs, Claude opens for a moment, then immediately crashes. Crash reports in `~/Library/Logs/DiagnosticReports/`.

**Most common cause:** the install raced past Claude's profile initialization. Claude needs ~2–5s to write `Local State`, `Cookies`, `Preferences` after `ollama launch claude-desktop`. If we quit Claude before those land, the profile is half-baked, and the next launch crashes.

cdo's installer polls for these markers (`wait_for_3p_bootstrap`) but has a 30s timeout. If your machine is slow or Claude is slow to start, the timeout might fire too soon.

Check whether the markers actually exist:

```bash
ls ~/Library/Application\ Support/Claude-3p/{Local\ State,Cookies,Preferences}
```

If any are missing, the bootstrap was incomplete. Recover with:

```bash
cdo restore                          # nukes the half-baked profile
export OLLAMA_API_KEY="sk-..."
cdo install --launch                 # bootstraps fresh
```

---

## "ollama launch claude-desktop fails: OLLAMA_API_KEY required"

Get a key at <https://ollama.com/settings/keys> (free signup). Set it once:

```bash
export OLLAMA_API_KEY="sk-..."
cdo install --launch
```

After this, the Claude-3p profile is bootstrapped. **Subsequent restarts via `cdo launch` don't need Ollama auth** — they go via plain `--user-data-dir` and skip the `ollama launch` call entirely.

If you accidentally ran `cdo restore` (or `ollama launch claude-desktop --restore`), you'll need to bootstrap again with the API key.

---

## "Gateway /v1/models returned 0 usable models { rawCount: N }"

Claude got `N` models from your /v1/models response but rejected all as "not usable" — usually because the `id` field doesn't match Anthropic's expected naming.

Claude expects model IDs like `claude-opus-4-7`, `claude-sonnet-4-6`, `claude-haiku-4-5`. The model picker is empty if none of your aliases match those names.

Fix: in `~/.config/cdo/config.yaml`, set aliases that Claude recognizes:

```yaml
aliases:
  claude-opus-4-7:   <your-best-model>
  claude-sonnet-4-6: <your-mid-model>
  claude-haiku-4-5:  <your-small-model>
```

Then `cdo launch` to reopen Claude.

---

## "cdo install --launch shows 'Load failed: 5: Input/output error'"

That's `launchctl load -w` complaining because the LaunchAgent is already loaded from a previous run. **Harmless.** The agent is still running.

If you want a clean restart of the proxy:

```bash
PID=$(launchctl list | grep com.cdo.proxy | awk '{print $1}')
kill "$PID"     # the LaunchAgent will respawn with KeepAlive: true
```

---

## "POST /v1/messages?beta=true returning 400"

Claude Desktop sends a beta endpoint with extra fields. cdo accepts most of them via `extra="allow"` but specific tool shapes can fail validation. The diagnostic logger we added during development is gone in v0.2+; if you need to debug, temporarily add to `routes/messages.py`:

```python
except ValidationError as e:
    import json
    from pathlib import Path
    diag = Path.home() / "Library" / "Logs" / "cdo" / "validation-errors.jsonl"
    diag.parent.mkdir(parents=True, exist_ok=True)
    with diag.open("a") as f:
        f.write(json.dumps({"error": str(e), "body_keys": list(raw.keys())}) + "\n")
    raise InvalidRequest(str(e)) from e
```

Restart the proxy (`pkill cdo`), reproduce the failing request from Claude, then `cat ~/Library/Logs/cdo/validation-errors.jsonl`. Most failures are due to a new tool type we don't recognize — fix at `models_types.py:AnthToolDefinition` or `translate/request.py`.

---

## "Chrome control / Mac control tools don't appear in Claude"

As of v0.5, cdo no longer ships its own Chrome / Mac MCP servers. Those features are provided by Anthropic's official **Control Chrome** and **Control Your Mac** Claude Extensions. To get them in 3P mode:

1. Open Claude.app in your *default* profile (quit 3P first, or launch a fresh Claude with no `--user-data-dir`).
2. Settings → Extensions → install **Control Chrome** and **Control Your Mac**.
3. Run `cdo import-from-default`. This copies the `.dxt` bundles + their installation manifest into `~/Library/Application Support/Claude-3p/Claude Extensions/`.
4. `cdo launch` to restart Claude in 3P mode. The new tools should appear in Cowork's tool picker.

Verify the extensions made it across:

```bash
ls "$HOME/Library/Application Support/Claude-3p/Claude Extensions/"
# should list ant.dir.ant.anthropic.chrome-control
# and the Mac control extension (id depends on the version)
```

## "Cowork still tries `tabs_context_mcp` / 'Claude in Chrome' first"

The Tier-B prompt injection tells the model not to use these. If you still see Cowork attempt them before falling back to your installed extension tools:

1. **Restart Claude with fresh MCP sessions**: `cdo launch`. Existing Cowork sessions cache tool lists.
2. **Check the proxy actually has the injection code**: `python -c "from cdo.translate.request import _LOCAL_TOOL_GUIDANCE; print(_LOCAL_TOOL_GUIDANCE[:80])"` should print `DEPLOYMENT NOTE (cdo proxy injection):` etc.
3. **Make sure the proxy LaunchAgent picked up the new code**: kill the proxy `kill $(launchctl list | awk '/com.cdo.proxy/ {print $1}')` — KeepAlive will respawn it with the latest code (editable install).
4. **Acceptable residual behavior**: Cowork's UI may STILL render a "Used Claude in Chrome" frame even when the underlying tool call goes to a "Control Chrome" tool — that's the Cowork frontend, not the model. As long as the actual tool firing is from your installed extension, the system is working.

## "Permission prompts in Claude Desktop for every tool call"

Claude Desktop shows a permission dialog the first time the model invokes any MCP/extension tool. Click **Always allow** in the dialog — it sticks for that tool against that server for the session.

If you want to reset all tool permissions, the toggles live in Claude Desktop's settings under **Tool permissions** / **MCP servers**. Note: there's no global "always allow all" — each tool has its own approval.

## "I'm coming from cdo v0.4 — what changed?"

v0.5 removed `cdo-chrome-mcp` and `cdo-mac-mcp`. Their replacements are Anthropic's official **Control Chrome** and **Control Your Mac** extensions, which are auto-imported from your default profile by `cdo install`. If you have the old `com.cdo.chrome-mcp` / `com.cdo.mac-mcp` LaunchAgents loaded:

```bash
cdo restore   # cleans up the legacy agents (best-effort) and the Claude-3p dir
cdo install --launch   # re-bootstraps with the new lean architecture
```

The `cdo chrome` subcommand is also gone — Chrome is now driven by the official extension, not by a side Chrome instance with `--remote-debugging-port`.

## "I want to start fresh"

```bash
cdo restore                 # remove Claude-3p + all cdo LaunchAgents
ollama launch claude-desktop --restore   # reset Claude.app to default profile
rm -rf ~/.config/cdo        # remove user config
```

Then re-install:

```bash
export OLLAMA_API_KEY="sk-..."
cdo install --launch
```

---

## Still stuck?

[File an issue](https://github.com/<your-handle>/cdo/issues) with:

1. `cdo doctor` output
2. `cdo --version`
3. Last 50 lines of `~/Library/Logs/Claude/main.log` filtered to `[custom-3p]`
4. Last 20 lines of `~/Library/Logs/cdo/cdo.log`
5. Output of `cat ~/Library/Application\ Support/Claude-3p/configLibrary/_meta.json` and the gateway config JSON next to it (redact the API key if you set a non-trivial one)
