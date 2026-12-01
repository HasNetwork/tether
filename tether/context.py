"""Context management helpers (output truncation).

Why truncate tool output?
One huge file read or verbose test log can flood the model's context window
and bury the original task. Keeping the tail preserves error tracebacks and
pytest summaries, which appear at the bottom.
"""


def truncate_text(text, max_chars):
    """Return text unchanged if within budget, else keep the last max_chars."""
    if text is None:
        return ""
    if max_chars is None or max_chars <= 0:
        return text
    if len(text) <= max_chars:
        return text

    total_len = len(text)
    tail = text[-max_chars:]
    notice = f"[TRUNCATED: output was {total_len} chars, showing last {max_chars} chars]\n"
    return notice + tail
