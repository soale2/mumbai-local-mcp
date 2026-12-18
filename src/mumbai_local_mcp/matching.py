"""Fuzzy matching of a typed key against a table of aliases."""

from rapidfuzz import fuzz, process


def similarity(query: str, choice: str, **_: object) -> float:
    """Return how much the query looks like the choice, from 0.0 to 1.0."""
    # This is the one place that rescales the rapidfuzz score from 0-100 to 0.0-1.0.
    return fuzz.WRatio(query, choice) / 100


def rank(key: str, aliases: dict[str, str]) -> list[tuple[str, float]]:
    """Return the target ids best first, with one entry per id and its best score.

    The argument aliases maps each alias to the id of its target.
    """
    # Several aliases can point to one target. The results come best first, so keep the first.
    best: dict[str, float] = {}
    for alias, score, _ in process.extract(key, aliases.keys(), scorer=similarity, limit=None):
        best.setdefault(aliases[alias], score)
    return list(best.items())
