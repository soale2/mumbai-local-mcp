"""Make station names comparable. The database and the queries use the same rule."""

import re

_TRAILING_WORD = re.compile(r"\s+(station|jn|junction|rly)\.?$")
_NOT_ALPHANUMERIC = re.compile(r"[^a-z0-9]")


def normalize(name: str) -> str:
    """Return a station name in lower case without a trailing label, spaces and punctuation."""
    without_label = _TRAILING_WORD.sub("", name.casefold().strip())
    return _NOT_ALPHANUMERIC.sub("", without_label)
