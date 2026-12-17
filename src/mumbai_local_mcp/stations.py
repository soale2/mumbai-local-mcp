"""Find stations from the free text that a rider types."""

import sqlite3
from dataclasses import dataclass

from rapidfuzz import fuzz, process

from mumbai_local_mcp.db import station_name
from mumbai_local_mcp.names import normalize

_MIN_SCORE = 0.70
_SUGGESTION_COUNT = 3
_AMBIGUOUS_GAP = 0.05
_CERTAIN_SCORE = 0.95


@dataclass
class StationMatch:
    """A station that matches a query, with the lines and branches it is on."""

    id: str
    name: str
    lines: list[str]
    branches: list[str]
    score: float


class StationNotFound(LookupError):
    """The error for a query that matches no station."""

    def __init__(self, query: str, suggestions: list[StationMatch]) -> None:
        super().__init__(f"No station matches {query!r}.")
        self.query = query
        self.suggestions = suggestions


class AmbiguousStation(LookupError):
    """The error for a query that matches two or more stations almost equally."""

    def __init__(self, query: str, candidates: list[StationMatch]) -> None:
        super().__init__(f"More than one station matches {query!r}.")
        self.query = query
        self.candidates = candidates


def find(conn: sqlite3.Connection, query: str, limit: int = 5) -> list[StationMatch]:
    """Return the stations that match the query, best match first."""
    key = normalize(query)
    if not key:
        return []
    exact = conn.execute(
        "SELECT station_id FROM station_aliases WHERE alias_norm = ?", (key,)
    ).fetchone()
    if exact:
        return [_match(conn, exact["station_id"], 1.0)]
    ranked = _rank_stations(conn, key, _MIN_SCORE)
    return [_match(conn, station_id, score) for station_id, score in ranked[:limit]]


def resolve(conn: sqlite3.Connection, query: str) -> StationMatch:
    """Return the one station that the query names.

    Raises:
        StationNotFound: No station matches the query.
        AmbiguousStation: Two stations match the query almost equally.
    """
    matches = find(conn, query)
    if not matches:
        raise StationNotFound(query, _suggestions(conn, query))
    if len(matches) > 1:
        top, second = matches[0].score, matches[1].score
        if top < _CERTAIN_SCORE and top - second <= _AMBIGUOUS_GAP:
            raise AmbiguousStation(query, matches)
    return matches[0]


def _similarity(query: str, choice: str, **_: object) -> float:
    # This is the one place that rescales the rapidfuzz score from 0-100 to 0.0-1.0.
    return fuzz.WRatio(query, choice) / 100


def _rank_stations(conn: sqlite3.Connection, key: str, min_score: float) -> list[tuple[str, float]]:
    aliases = {
        row["alias_norm"]: row["station_id"]
        for row in conn.execute("SELECT alias_norm, station_id FROM station_aliases")
    }
    # Several aliases can point to one station. The results come best first, so keep the first.
    best: dict[str, float] = {}
    for alias, score, _ in process.extract(key, aliases.keys(), scorer=_similarity, limit=None):
        if score >= min_score:
            best.setdefault(aliases[alias], score)
    return list(best.items())


def _suggestions(conn: sqlite3.Connection, query: str) -> list[StationMatch]:
    key = normalize(query)
    if not key:
        return []
    ranked = _rank_stations(conn, key, 0)
    return [_match(conn, station_id, score) for station_id, score in ranked[:_SUGGESTION_COUNT]]


def _match(conn: sqlite3.Connection, station_id: str, score: float) -> StationMatch:
    name = station_name(conn, station_id)
    rows = conn.execute(
        "SELECT DISTINCT line_id, branch FROM line_stations WHERE station_id = ?"
        " ORDER BY line_id, branch",
        (station_id,),
    ).fetchall()
    lines = list(dict.fromkeys(row["line_id"] for row in rows))
    return StationMatch(station_id, name, lines, [row["branch"] for row in rows], score)
