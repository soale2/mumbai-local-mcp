"""Find a railway line from the free text that a rider types, and describe the line."""

import sqlite3
from dataclasses import dataclass

from mumbai_local_mcp.matching import rank
from mumbai_local_mcp.names import normalize

_MIN_SCORE = 0.80
_AMBIGUOUS_GAP = 0.05


@dataclass
class StationOnLine:
    """A station on a branch, with the other lines that stop there."""

    name: str
    interchange: bool
    other_lines: list[str]


@dataclass
class BranchInfo:
    """A branch of a line. The field starts_at is the junction station, or None."""

    name: str
    starts_at: str | None
    stations: list[StationOnLine]


@dataclass
class LineInfo:
    """A line with its branches."""

    id: str
    name: str
    branches: list[BranchInfo]


class LineNotFound(LookupError):
    """The error for a query that does not name one line clearly."""

    def __init__(self, query: str, suggestions: list[str]) -> None:
        super().__init__(f"No line matches {query!r}.")
        self.query = query
        self.suggestions = suggestions


def resolve_line(conn: sqlite3.Connection, query: str) -> str:
    """Return the id of the line that the query names.

    Raises:
        LineNotFound: No line matches the query, or two lines match it almost equally.
    """
    key = normalize(query)
    aliases = {
        row["alias_norm"]: row["line_id"]
        for row in conn.execute("SELECT alias_norm, line_id FROM line_aliases")
    }
    if key in aliases:
        return aliases[key]
    ranked = rank(key, aliases)
    if _has_clear_winner([score for _, score in ranked]):
        return ranked[0][0]
    raise LineNotFound(query, [_line_name(conn, line_id) for line_id, _ in ranked])


def line_info(conn: sqlite3.Connection, line_id: str) -> LineInfo:
    """Return the branches of a line and the stations on each branch."""
    rows = conn.execute(
        "SELECT branch, station_id FROM line_stations AS ls WHERE line_id = ?"
        # Branches keep the order of first appearance. Stations follow seq.
        " ORDER BY (SELECT MIN(rowid) FROM line_stations"
        " WHERE line_id = ls.line_id AND branch = ls.branch), seq",
        (line_id,),
    ).fetchall()
    stations_by_branch: dict[str, list[str]] = {}
    for row in rows:
        stations_by_branch.setdefault(row["branch"], []).append(row["station_id"])
    branches = [
        _branch_info(conn, line_id, branch, station_ids)
        for branch, station_ids in stations_by_branch.items()
    ]
    return LineInfo(line_id, _line_name(conn, line_id), branches)


def _has_clear_winner(scores: list[float]) -> bool:
    if not scores or scores[0] < _MIN_SCORE:
        return False
    return len(scores) == 1 or scores[0] - scores[1] > _AMBIGUOUS_GAP


def _line_name(conn: sqlite3.Connection, line_id: str) -> str:
    return conn.execute("SELECT name FROM lines WHERE id = ?", (line_id,)).fetchone()["name"]


def _branch_info(
    conn: sqlite3.Connection, line_id: str, branch: str, station_ids: list[str]
) -> BranchInfo:
    stations = [_station_on_line(conn, line_id, station_id) for station_id in station_ids]
    return BranchInfo(branch, _junction_name(conn, line_id, branch, station_ids[0]), stations)


def _junction_name(
    conn: sqlite3.Connection, line_id: str, branch: str, first_station_id: str
) -> str | None:
    # The junction is the station just before the first own station in the full path.
    row = conn.execute(
        "SELECT s.name FROM line_paths AS previous"
        " JOIN line_paths AS first ON first.line_id = previous.line_id"
        " AND first.branch = previous.branch AND previous.seq = first.seq - 1"
        " JOIN stations AS s ON s.id = previous.station_id"
        " WHERE first.line_id = ? AND first.branch = ? AND first.station_id = ?",
        (line_id, branch, first_station_id),
    ).fetchone()
    return row["name"] if row else None


def _station_on_line(conn: sqlite3.Connection, line_id: str, station_id: str) -> StationOnLine:
    station = conn.execute(
        "SELECT name, interchange FROM stations WHERE id = ?", (station_id,)
    ).fetchone()
    others = conn.execute(
        "SELECT DISTINCT l.name FROM line_stations AS ls JOIN lines AS l ON l.id = ls.line_id"
        " WHERE ls.station_id = ? AND ls.line_id != ? ORDER BY l.name",
        (station_id, line_id),
    ).fetchall()
    return StationOnLine(station["name"], bool(station["interchange"]), [r["name"] for r in others])
