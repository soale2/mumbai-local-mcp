"""Give the timetable tools to MCP clients."""

import argparse
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import date as Date
from datetime import datetime, time
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from mumbai_local_mcp import lines, routes, stations, trains
from mumbai_local_mcp.db import line_start_dates, meta, open_db
from mumbai_local_mcp.timeutil import IST, now_ist, parse_user_time

NOTICE = "Times are scheduled, not live."
SAME_STATION = "From and to are the same station."
_MIN_LIMIT = 1
_MAX_LIMIT = 20
_EXACT_SCORE = 1.0

mcp = MCPServer("mumbai-local")


@mcp.tool()
def find_station(name: str) -> dict[str, Any]:
    """Find the stations that match a name, best match first.

    Use this tool when you are not sure of the name of a station.
    """
    with _connect() as conn:
        matches = stations.find(conn, name)
        return _envelope(conn, {"matches": [asdict(match) for match in matches]})


@mcp.tool()
def next_trains(
    from_station: str,
    to_station: str,
    after_time: str | None = None,
    date: str | None = None,
    type: Literal["any", "fast", "slow"] = "any",
    ac: Literal["any", "yes", "no"] = "any",
    limit: int = 5,
) -> dict[str, Any]:
    """Find the next direct Mumbai local trains from one station to another station.

    The times are scheduled times from the official timetable. They are not live.
    Use find_station when you are not sure of the name of a station.
    Use route when the trip needs a change of train.
    "line" names the line of each train. Two lines can connect the same two stations.
    "timetable_effective" gives the start date of the official timetable of each line.
    The railway can change trains after that date.

    Args:
        from_station: The station where the trip starts.
        to_station: The station where the trip ends.
        after_time: The earliest departure, for example "6:05 pm".
            The default is now in India.
        date: The date of the trip as YYYY-MM-DD. The default is today in India.
        type: "fast" for fast trains, "slow" for trains that stop at all stations, or "any".
        ac: "yes" for AC trains only, "no" for non-AC trains only, or "any".
        limit: The maximum number of trains, from 1 to 20.
    """
    with _connect() as conn:
        try:
            origin, destination = _resolve_trip(conn, from_station, to_station)
            when = _departure_after(after_time, date)
        except (stations.StationNotFound, stations.AmbiguousStation, ValueError) as error:
            return _envelope(conn, _error_body(error))
        options, warnings = trains.next_trains(
            conn,
            origin.id,
            destination.id,
            when=when,
            type=type,
            ac=ac,
            limit=min(max(limit, _MIN_LIMIT), _MAX_LIMIT),
        )
        warnings = [
            *_read_as_warnings({from_station: origin, to_station: destination}),
            *warnings,
        ]
        body = {
            "from": origin.name,
            "to": destination.name,
            "trains": [asdict(option) for option in options],
        }
        return _envelope(conn, body, warnings, {option.line for option in options})


@mcp.tool()
def route(from_station: str, to_station: str) -> dict[str, Any]:
    """Plan a trip between two Mumbai local stations, with the changes between lines.

    Use this tool when no direct train connects the two stations.
    The result gives the legs of the trip. Each leg is one train ride, from "board" to "alight".
    "changes" gives the stations where the rider changes trains.
    "stops" counts the stations on the line after "board", up to and including "alight".
    "total_stops" is the sum for all legs. A fast train stops at fewer stations.
    This tool does not give times. Call next_trains for each leg to get times.

    Args:
        from_station: The station where the trip starts.
        to_station: The station where the trip ends.
    """
    with _connect() as conn:
        try:
            origin, destination = _resolve_trip(conn, from_station, to_station)
            plan = routes.plan_route(conn, origin.id, destination.id)
            if plan is None:
                raise ValueError(f"No route connects {origin.name} and {destination.name}.")
        except (stations.StationNotFound, stations.AmbiguousStation, ValueError) as error:
            return _envelope(conn, _error_body(error))
        warnings = _read_as_warnings({from_station: origin, to_station: destination})
        if plan.changes and trains.has_direct_train(conn, origin.id, destination.id):
            warnings.append(
                f"Some trains go direct from {origin.name} to {destination.name}."
                " Use next_trains to get the times."
            )
        body = {"from": origin.name, "to": destination.name, **asdict(plan)}
        return _envelope(conn, body, warnings, {leg.line for leg in plan.legs})


@mcp.tool()
def line_info(line: str) -> dict[str, Any]:
    """Give the branches of a Mumbai local line and the stations on each branch, in order.

    "starts_at" is the junction where a branch leaves the line. It is null for the main branch.
    "other_lines" gives the other lines that stop at a station.
    "interchange" marks the main change stations only. A station with "other_lines" can have
    "interchange" false.

    Args:
        line: The name of the line: "Central", "Harbour", "Trans-Harbour" or "Western".
            Common names such as "main line" or "WR" also work.
    """
    with _connect() as conn:
        try:
            info = lines.line_info(conn, lines.resolve_line(conn, line))
        except lines.LineNotFound as error:
            return _envelope(conn, _error_body(error))
        return _envelope(conn, {"line": asdict(info)}, line_names={info.name})


def main() -> None:
    """Run the MCP server with the transport that the command line gives."""
    parser = argparse.ArgumentParser(prog="mumbai-local-mcp", description=__doc__)
    parser.add_argument("--transport", choices=["stdio"], default="stdio")
    args = parser.parse_args()
    mcp.run(args.transport)


def _connect() -> closing[sqlite3.Connection]:
    # A sqlite3 connection in a "with" block ends a transaction, but it does not close.
    return closing(open_db())


def _envelope(
    conn: sqlite3.Connection,
    body: dict[str, Any],
    warnings: list[str] | None = None,
    line_names: set[str] | None = None,
) -> dict[str, Any]:
    # An answer that names no line gives the start dates of all lines.
    start_dates = {
        name: day
        for name, day in line_start_dates(conn).items()
        if not line_names or name in line_names
    }
    return {
        "data_as_of": meta(conn)["built_at"],
        "timetable_effective": start_dates,
        "notice": NOTICE,
        "warnings": warnings or [],
        **body,
    }


def _resolve_trip(
    conn: sqlite3.Connection, from_station: str, to_station: str
) -> tuple[stations.StationMatch, stations.StationMatch]:
    origin = stations.resolve(conn, from_station)
    destination = stations.resolve(conn, to_station)
    if origin.id == destination.id:
        raise ValueError(SAME_STATION)
    return origin, destination


def _read_as_warnings(matches: dict[str, stations.StationMatch]) -> list[str]:
    return [
        f"{typed!r} was read as {match.name}."
        for typed, match in matches.items()
        if match.score < _EXACT_SCORE
    ]


def _error_body(error: Exception) -> dict[str, Any]:
    if isinstance(error, stations.StationNotFound):
        suggestions = [match.name for match in error.suggestions]
    elif isinstance(error, stations.AmbiguousStation):
        suggestions = [match.name for match in error.candidates]
    elif isinstance(error, lines.LineNotFound):
        suggestions = error.suggestions
    else:
        suggestions = []
    return {"error": str(error), "suggestions": suggestions}


def _departure_after(after_time: str | None, trip_date: str | None) -> datetime:
    now = now_ist()
    day = _parse_date(trip_date) if trip_date else now.date()
    if after_time is None:
        return datetime.combine(day, now.time().replace(tzinfo=None), IST)
    return datetime.combine(day, time(*divmod(parse_user_time(after_time), 60)), IST)


def _parse_date(text: str) -> Date:
    try:
        return Date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"Couldn't read date '{text}'. Use YYYY-MM-DD, e.g. 2026-12-21.") from None
