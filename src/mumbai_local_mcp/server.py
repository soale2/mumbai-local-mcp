"""Give the timetable tools to MCP clients."""

import argparse
import sqlite3
from contextlib import closing
from dataclasses import asdict
from datetime import date as Date
from datetime import datetime, time
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from mumbai_local_mcp import stations, trains
from mumbai_local_mcp.db import meta, open_db
from mumbai_local_mcp.timeutil import IST, now_ist, parse_user_time

NOTICE = "Times are scheduled, not live."
SAME_STATION = "From and to are the same station."
_MIN_LIMIT = 1
_MAX_LIMIT = 20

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

    Args:
        from_station: The station where the trip starts.
        to_station: The station where the trip ends.
        after_time: The earliest departure, for example "18:05" or "6:05 pm".
            The default is now in India.
        date: The date of the trip as YYYY-MM-DD. The default is today in India.
        type: "fast" for fast trains, "slow" for trains that stop at all stations, or "any".
        ac: "yes" for AC trains only, "no" for non-AC trains only, or "any".
        limit: The maximum number of trains, from 1 to 20.
    """
    with _connect() as conn:
        try:
            origin = stations.resolve(conn, from_station)
            destination = stations.resolve(conn, to_station)
            if origin.id == destination.id:
                raise ValueError(SAME_STATION)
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
        body = {
            "from": origin.name,
            "to": destination.name,
            "trains": [asdict(option) for option in options],
        }
        return _envelope(conn, body, warnings)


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
    conn: sqlite3.Connection, body: dict[str, Any], warnings: list[str] | None = None
) -> dict[str, Any]:
    info = meta(conn)
    return {
        "data_as_of": info["built_at"],
        "timetable_effective": info["timetable_effective"],
        "notice": NOTICE,
        "warnings": warnings or [],
        **body,
    }


def _error_body(error: Exception) -> dict[str, Any]:
    if isinstance(error, stations.StationNotFound):
        suggestions = error.suggestions
    elif isinstance(error, stations.AmbiguousStation):
        suggestions = error.candidates
    else:
        suggestions = []
    return {"error": str(error), "suggestions": [match.name for match in suggestions]}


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
