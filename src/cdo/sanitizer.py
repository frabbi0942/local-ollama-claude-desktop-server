"""Streaming text sanitizer + thinking-block extractor.

State machine. Holds a small buffer to disambiguate `<...>` sequences
across chunk boundaries. See spec §6.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import Enum, auto


# ---------- Events ----------


@dataclass(frozen=True)
class TextEvent:
    text: str


@dataclass(frozen=True)
class ThinkingEnter:
    pass


@dataclass(frozen=True)
class ThinkingExit:
    pass


@dataclass(frozen=True)
class ThinkingDelta:
    text: str


# ---------- Tag tables ----------


DROP_TOKENS: frozenset[str] = frozenset({
    "<|im_start|>", "<|im_end|>",
    "<|endoftext|>", "<|begin_of_text|>", "<|eot_id|>",
    "<|start_header_id|>", "<|end_header_id|>",
    "<|start|>", "<|return|>", "<|constrain|>",
    "<|tool_call|>", "<|tool_response|>",
})

THINKING_OPEN: frozenset[str] = frozenset({
    "<think>",
    "<thinking>",
    "<|channel|>analysis<|message|>",
})

THINKING_CLOSE: frozenset[str] = frozenset({
    "</think>",
    "</thinking>",
    "<|end|>",
    "<|channel|>final<|message|>",
})

ALL_TAGS: frozenset[str] = DROP_TOKENS | THINKING_OPEN | THINKING_CLOSE
MAX_TAG_LEN: int = max(len(t) for t in ALL_TAGS) + 1


# ---------- State ----------


class _State(Enum):
    TEXT = auto()
    THINKING = auto()


# ---------- Sanitizer ----------


class Sanitizer:
    """Stream-friendly state machine. Feed chunks; receive events."""

    def __init__(self) -> None:
        self._state: _State = _State.TEXT
        self._buf: str = ""

    # --- public API ---

    def feed(self, chunk: str) -> Iterator[object]:
        # Batch contiguous plain-text runs into single events so callers
        # see one TextEvent per text run, not one per character.
        i = 0
        n = len(chunk)
        while i < n:
            ch = chunk[i]
            if not self._buf and ch != "<":
                start = i
                while i < n and chunk[i] != "<":
                    i += 1
                yield from self._emit_text(chunk[start:i])
                continue
            yield from self._step(ch)
            i += 1

    def flush(self) -> Iterator[object]:
        if self._buf:
            yield from self._emit_text(self._buf)
            self._buf = ""

    # --- internals ---

    def _emit_text(self, s: str) -> Iterator[object]:
        if not s:
            return
        if self._state is _State.TEXT:
            yield TextEvent(s)
        else:
            yield ThinkingDelta(s)

    def _is_prefix_of_any(self, s: str) -> bool:
        return any(t.startswith(s) for t in ALL_TAGS)

    def _step(self, ch: str) -> Iterator[object]:
        """Single-char disambiguation step, used while we hold a buffer."""
        self._buf += ch

        # Exact-match against tag tables.
        if self._buf in DROP_TOKENS:
            self._buf = ""
            return
        if self._buf in THINKING_OPEN:
            if self._state is _State.TEXT:
                self._buf = ""
                self._state = _State.THINKING
                yield ThinkingEnter()
                return
            # Already thinking — treat the marker as content.
            yield from self._emit_text(self._buf)
            self._buf = ""
            return
        if self._buf in THINKING_CLOSE:
            if self._state is _State.THINKING:
                self._buf = ""
                self._state = _State.TEXT
                yield ThinkingExit()
                return
            # In TEXT state, a stray close marker is just dropped.
            self._buf = ""
            return

        # Still a viable prefix?
        if self._is_prefix_of_any(self._buf):
            # Defensive cap — unreachable in normal operation since prefixes
            # cannot exceed MAX_TAG_LEN, but guards against bugs.
            if len(self._buf) > MAX_TAG_LEN:
                yield from self._emit_text(self._buf)
                self._buf = ""
            return

        # Not a prefix anymore — false alarm. Find the longest non-empty proper
        # suffix of the buffer that is itself a viable tag prefix. Emit the
        # part before that suffix as text, and reseat the buffer to the suffix
        # so a real tag starting there isn't lost.
        buf = self._buf
        for k in range(1, len(buf)):
            suffix = buf[k:]
            if self._is_prefix_of_any(suffix):
                yield from self._emit_text(buf[:k])
                self._buf = suffix
                return
        yield from self._emit_text(buf)
        self._buf = ""
