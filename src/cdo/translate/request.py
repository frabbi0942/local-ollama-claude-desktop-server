"""Translate Anthropic Messages API requests into Ollama chat requests."""

from __future__ import annotations

from cdo.errors import InvalidRequest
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


def _translate_message(msg: AnthMessage) -> list[OllamaMessage]:
    """A single Anthropic message can produce one or more Ollama messages.

    Tool results in a user message become standalone tool-role messages;
    everything else collapses into one message.
    """
    text_parts: list[str] = []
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
            raise InvalidRequest(
                "image content blocks are not supported in this build "
                "(Plan B will add vision support)"
            )
        elif isinstance(block, AnthDocumentBlock):
            raise InvalidRequest(
                "document content blocks are not supported in this build "
                "(Plan B will add PDF support)"
            )

    out: list[OllamaMessage] = []
    if text_parts or tool_calls:
        out.append(OllamaMessage(
            role=msg.role,
            content="".join(text_parts),
            tool_calls=tool_calls or None,
        ))
    out.extend(tool_results)
    return out


def to_ollama_request(req: AnthMessagesRequest, ollama_model: str) -> OllamaChatRequest:
    """Pure function: Anthropic request → Ollama chat request."""

    messages: list[OllamaMessage] = []

    system_text = _system_to_string(req.system)
    if system_text:
        messages.append(OllamaMessage(role="system", content=system_text))

    for m in req.messages:
        messages.extend(_translate_message(m))

    tools = None
    if req.tools:
        tools = [
            OllamaToolDefinition(
                type="function",
                function={
                    "name": t.name,
                    **({"description": t.description} if t.description else {}),
                    "parameters": t.input_schema,
                },
            )
            for t in req.tools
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
