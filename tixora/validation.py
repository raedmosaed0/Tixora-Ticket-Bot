"""Validation and sanitising of user supplied text."""

from __future__ import annotations

import re

from .errors import TixoraError

# Control characters and bidirectional overrides that can disguise text.
_UNSAFE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
_INVISIBLE = re.compile(r"[\s\u200b-\u200f\u2060\ufeff]")


def clean_text(
    value: str | None,
    *,
    field: str,
    min_length: int = 0,
    max_length: int,
    single_line: bool = False,
) -> str:
    """Return a cleaned copy of *value*, or raise TixoraError if it is invalid."""
    text = (value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _UNSAFE.sub("", text)
    if single_line:
        text = " ".join(text.split())
    else:
        text = re.sub(r"\n{3,}", "\n\n", text).strip()

    visible = len(_INVISIBLE.sub("", text))
    if visible == 0:
        text = ""
    if min_length and visible < min_length:
        raise TixoraError(f"**{field}** must contain at least {min_length} visible characters.")
    if len(text) > max_length:
        raise TixoraError(f"**{field}** cannot be longer than {max_length} characters.")
    return text
