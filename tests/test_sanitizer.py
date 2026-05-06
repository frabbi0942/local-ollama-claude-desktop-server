from cdo.sanitizer import (
    Sanitizer,
    TextEvent,
    ThinkingDelta,
    ThinkingEnter,
    ThinkingExit,
)


def collect(s: Sanitizer, *chunks: str) -> list[object]:
    out: list[object] = []
    for chunk in chunks:
        out.extend(s.feed(chunk))
    out.extend(s.flush())
    return out


def test_empty_input_yields_no_events():
    s = Sanitizer()
    assert collect(s) == []


def test_plain_text_is_emitted_unchanged():
    s = Sanitizer()
    out = collect(s, "Hello ", "world")
    assert out == [TextEvent("Hello "), TextEvent("world")]


def test_drop_token_im_start_is_silently_dropped():
    s = Sanitizer()
    out = collect(s, "<|im_start|>actual content")
    assert out == [TextEvent("actual content")]


def test_drop_token_split_across_chunks():
    s = Sanitizer()
    out = collect(s, "<|im_", "start|>actual")
    assert out == [TextEvent("actual")]


def test_drop_token_endoftext():
    s = Sanitizer()
    out = collect(s, "done<|endoftext|>")
    assert out == [TextEvent("done")]


def test_false_alarm_lt_emits_as_text():
    s = Sanitizer()
    # `<x>` is not a known tag; should be emitted as text
    out = collect(s, "<x>not a tag")
    # The exact splitting depends on disambiguation; the concatenation must round-trip.
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == "<x>not a tag"


def test_lone_lt_at_end_of_stream_flushed_as_text():
    s = Sanitizer()
    out = collect(s, "ok<")
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == "ok<"


def test_stuck_buffer_caps_at_max_tag_length():
    # A long run starting with `<` that never matches anything must flush
    # rather than buffer forever.
    s = Sanitizer()
    junk = "<" + "x" * 100
    out = collect(s, junk)
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == junk


def test_drop_token_at_buffer_boundary_doesnt_leak():
    s = Sanitizer()
    out = collect(s, "before<|im_start|>after")
    text = "".join(e.text for e in out if isinstance(e, TextEvent))
    assert text == "beforeafter"
