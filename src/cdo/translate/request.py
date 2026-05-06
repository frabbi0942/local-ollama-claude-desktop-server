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
