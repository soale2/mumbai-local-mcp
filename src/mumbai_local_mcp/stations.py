"""Find stations from the free text that a rider types."""

import sqlite3
from dataclasses import dataclass

from mumbai_local_mcp.db import station_name
from mumbai_local_mcp.matching import rank
from mumbai_local_mcp.names import normalize

_MIN_SCORE = 0.70
_SUGGESTION_COUNT = 3
_AMBIGUOUS_GAP = 0.05
_CERTAIN_SCORE = 0.95


@dataclass
class LineBranch:
    """A branch of a line. The field line is the display name of the line."""

    line: str
    branch: str


@dataclass
class StationMatch:
    """A station that matches a query, with each line and branch it is on."""

    id: str
    name: str
    lines: list[LineBranch]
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


def _rank_stations(conn: sqlite3.Connection, key: str, min_score: float) -> list[tuple[str, float]]:
    aliases = {
        row["alias_norm"]: row["station_id"]
        for row in conn.execute("SELECT alias_norm, station_id FROM station_aliases")
    }
    return [(station_id, score) for station_id, score in rank(key, aliases) if score >= min_score]


def _suggestions(conn: sqlite3.Connection, query: str) -> list[StationMatch]:
    key = normalize(query)
    if not key:
        return []
    ranked = _rank_stations(conn, key, 0)
    return [_match(conn, station_id, score) for station_id, score in ranked[:_SUGGESTION_COUNT]]


def _match(conn: sqlite3.Connection, station_id: str, score: float) -> StationMatch:
    name = station_name(conn, station_id)
    rows = conn.execute(
        "SELECT l.name, ls.branch FROM line_stations AS ls JOIN lines AS l ON l.id = ls.line_id"
        " WHERE ls.station_id = ? ORDER BY l.id, ls.branch",
        (station_id,),
    ).fetchall()
    lines = [LineBranch(row["name"], row["branch"]) for row in rows]
    return StationMatch(station_id, name, lines, score)
