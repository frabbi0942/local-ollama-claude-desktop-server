"""Translate Anthropic Messages API requests into Ollama chat requests."""

from __future__ import annotations

from cdo.config import MediaConfig
from cdo.errors import InvalidRequest
from cdo.media import prepare_image, prepare_pdf
from cdo.models_types import (
    AnthDocumentBlock,
    AnthImageBlock,
    AnthMessage,
    AnthMessagesRequest,
    AnthTextBlock,
    AnthThinkingBlock,
    AnthToolResultBlock,
    AnthToolUseBlock,
    OllamaChatRequest,
    OllamaMessage,
    OllamaOptions,
    OllamaToolCall,
    OllamaToolDefinition,
)


_TOOLU_PREFIX = "toolu_"


def _strip_toolu(anth_id: str) -> str:
    return anth_id[len(_TOOLU_PREFIX):] if anth_id.startswith(_TOOLU_PREFIX) else anth_id


# System message we append AFTER any Cowork-provided system prompt to
# redirect tool selection toward local MCP servers (cdo-web-mcp,
# cdo-chrome-mcp, cdo-mac-mcp). Without this, local models trained on
# Anthropic-style prompts strongly prefer the built-in `tabs_context_mcp`
# / "Claude in Chrome" tools — which require a Cloud-only Anthropic
# extension that isn't installed in 3P deployments. Every browser task
# spends 1-2 turns hitting "extension isn't connected" before falling
# back. This guidance fires before tool selection happens.
#
# The cost is ~150 tokens per request. Cheap insurance.
_LOCAL_TOOL_GUIDANCE = """
DEPLOYMENT NOTE (cdo proxy injection):

This Claude Desktop is running in 3P mode against a local Ollama model.
The "Claude in Chrome" / `tabs_context_mcp` / `tabs` / browser extension
tools DO NOT EXIST in this deployment — if you try to call them you
will hallucinate a tool that isn't in your tools list. Calls will fail
silently or return "extension isn't connected" errors. Do not call them.

For browser/page tasks, use the actual MCP tools that ARE in your tools
list. They have a `mcp__cdo-<server>__` prefix in their full names:

  - `mcp__cdo-chrome__chrome_navigate(url)` — opens URL in the user's
    real Chrome, returns rendered DOM. Tab stays open. Use for
    "look up X on Y site", "find current scores/news/prices",
    "open X in chrome", "navigate to <site>", etc. PREFER THIS for
    any browser-control task.
  - `mcp__cdo-chrome__chrome_screenshot(url)` — PNG of the page.
  - `mcp__cdo-chrome__chrome_evaluate(url, expression)` — runs JS,
    returns JSON value. Use for structured extraction.
  - `mcp__cdo-chrome__chrome_get_html(url)` — full outerHTML. AVOID
    for heavy sites — chrome_navigate's text is usually enough and
    avoids 5MB+ context-overflow payloads.
  - `mcp__cdo-web__web_search(query)` — privacy-respecting search via
    camofox.
  - `mcp__cdo-web__fetch_page(url)` — quick text fetch via camofox.

For URLs the user wants launched but not read, use
`mcp__cdo-mac__mac_open_url(url)`.

When picking a browser tool for "open X in chrome and read me Y", the
correct tool is `mcp__cdo-chrome__chrome_navigate(url=...)`. Do not
substitute Cowork's built-in `tabs` / `tabs_context_mcp` / "Claude in
Chrome" — those will fail in this 3P deployment.
""".strip()


# Names of tools registered by cdo's MCP servers. If ANY of these
# appear in the request's tool list, we know the deployment has local
# MCP servers available and can safely redirect the model to them.
_LOCAL_MCP_TOOL_NAMES = frozenset({
    # cdo-chrome-mcp
    "chrome_navigate", "chrome_get_html", "chrome_screenshot",
    "chrome_evaluate", "chrome_list_tabs", "chrome_open_tab",
    "chrome_close_tab",
    # cdo-web-mcp
    "web_search", "fetch_page", "screenshot",
    # cdo-mac-mcp
    "mac_clipboard_read", "mac_clipboard_write", "mac_notification",
    "mac_open_app", "mac_open_url", "mac_list_running_apps",
    "mac_get_frontmost_app", "mac_say", "mac_battery_status",
    "mac_screen_info",
})


def _has_local_mcp_tools(tools) -> bool:
    """Return True if at least one of cdo's local MCP tools is in the
    request's tool list.

    Claude Desktop namespaces tools from `managedMcpServers` as
    `mcp__<server-name>__<tool-name>` (e.g. `mcp__cdo-chrome__chrome_navigate`).
    We match by the suffix after the last `__`, so both prefixed and
    bare names are recognized — the bare form supports any future
    transport that doesn't apply the prefix.

    Used to decide whether to inject _LOCAL_TOOL_GUIDANCE — pointless
    to redirect to local tools that aren't actually registered.
    """
    if not tools:
        return False
    for t in tools:
        bare = t.name.rsplit("__", 1)[-1]
        if bare in _LOCAL_MCP_TOOL_NAMES:
            return True
    return False


def _system_to_string(system: str | list[AnthTextBlock] | None) -> str | None:
    if system is None:
        return None
    if isinstance(system, str):
        return system
    return "".join(block.text for block in system)


def _translate_message(
    msg: AnthMessage,
    *,
    media_cfg: MediaConfig,
) -> list[OllamaMessage]:
    """A single Anthropic message can produce one or more Ollama messages.

    Tool results in a user message become standalone tool-role messages;
    everything else collapses into one message.
    """
    text_parts: list[str] = []
    images_acc: list[str] = []
    tool_calls: list[OllamaToolCall] = []
    tool_results: list[OllamaMessage] = []

    for block in msg.content:
        if isinstance(block, AnthTextBlock):
            text_parts.append(block.text)
        elif isinstance(block, AnthThinkingBlock):
            # Historical thinking is not re-fed to the model.
            continue
        elif isinstance(block, AnthToolUseBlock):
            tool_calls.append(OllamaToolCall(
                id=_strip_toolu(block.id),
                function={"name": block.name, "arguments": block.input},
            ))
        elif isinstance(block, AnthToolResultBlock):
            content = (
                block.content
                if isinstance(block.content, str)
                else "".join(t.text for t in block.content)
            )
            tool_results.append(OllamaMessage(
                role="tool",
                tool_call_id=_strip_toolu(block.tool_use_id),
                content=content,
            ))
        elif isinstance(block, AnthImageBlock):
            images_acc.append(prepare_image(block, media_cfg))
        elif isinstance(block, AnthDocumentBlock):
            if block.source.type == "text":
                # Plain-text document — inline into content
                text_parts.append(f"\n[document {block.title or ''}]\n{block.source.data}\n")
            elif block.source.media_type == "application/pdf":
                page_images, extracted = prepare_pdf(block, media_cfg)
                images_acc.extend(page_images)
                if extracted.strip():
                    text_parts.append(
                        f"\n[PDF: {block.title or 'document'} — "
                        f"{len(page_images)} pages]\n"
                        f"Extracted text:\n{extracted}\n"
                    )
                else:
                    text_parts.append(
                        f"\n[PDF: {block.title or 'document'} — "
                        f"{len(page_images)} pages, image-rendered]\n"
                    )
            else:
                raise InvalidRequest(
                    f"unsupported document media_type: {block.source.media_type}"
                )

    out: list[OllamaMessage] = []
    if text_parts or tool_calls or images_acc:
        out.append(OllamaMessage(
            role=msg.role,
            content="".join(text_parts),
            images=images_acc or None,
            tool_calls=tool_calls or None,
        ))
    out.extend(tool_results)
    return out


def to_ollama_request(
    req: AnthMessagesRequest,
    ollama_model: str,
    *,
    media_cfg: MediaConfig | None = None,
) -> OllamaChatRequest:
    """Pure function: Anthropic request → Ollama chat request."""
    media_cfg = media_cfg or MediaConfig()

    messages: list[OllamaMessage] = []

    system_text = _system_to_string(req.system)
    if system_text:
        messages.append(OllamaMessage(role="system", content=system_text))

    # Append our local-tool-guidance system message AFTER any Cowork
    # system prompt so it has higher recency weight in the model's
    # tool-selection attention. Only inject when there's at least one
    # local MCP tool in the request (otherwise the guidance has nothing
    # to redirect to).
    if _has_local_mcp_tools(req.tools):
        messages.append(
            OllamaMessage(role="system", content=_LOCAL_TOOL_GUIDANCE))

    for m in req.messages:
        messages.extend(_translate_message(m, media_cfg=media_cfg))

    tools = None
    if req.tools:
        # Server-side tools (web_search_20250305, bash_20250124, etc.) have no
        # input_schema and are executed by Anthropic's servers. Local Ollama
        # has no equivalent, so we drop them silently — the model just won't
        # see them as available. See AnthToolDefinition docstring.
        forwardable = [t for t in req.tools if t.input_schema is not None]
        if forwardable:
            tools = [
                OllamaToolDefinition(
                    type="function",
                    function={
                        "name": t.name,
                        **({"description": t.description} if t.description else {}),
                        "parameters": t.input_schema,
                    },
                )
                for t in forwardable
            ]

    options = OllamaOptions(
        num_predict=req.max_tokens,
        temperature=req.temperature,
        top_p=req.top_p,
        top_k=req.top_k,
        stop=req.stop_sequences,
    )

    return OllamaChatRequest(
        model=ollama_model,
        messages=messages,
        stream=req.stream,
        tools=tools,
        options=options,
    )
