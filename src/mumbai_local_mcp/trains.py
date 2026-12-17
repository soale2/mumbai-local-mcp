"""Find the next direct trains from one station to another station."""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import takewhile
from typing import Literal

from mumbai_local_mcp.db import meta
from mumbai_local_mcp.timeutil import IST, day_kind, fmt_min, runs_on

TripKind = Literal["fast", "slow"]
BranchPaths = dict[str, list[list[str]]]

_MINUTES_PER_DAY = 1440
_STALE_AFTER_DAYS = 30
_MAIN_BRANCH = "main"
_SATURDAY = 5

_TRIP_QUERY = """
SELECT t.id, t.number, t.line_id, t.ac, t.non_ac_at_weekends, t.cars, t.days,
       t.ladies_special, origin.name AS origin, dest.name AS destination,
       dep.station_id AS from_id, dep.seq AS from_seq, dep.dep_min, dep.platform,
       arr.station_id AS to_id, arr.seq AS to_seq, COALESCE(arr.arr_min, arr.dep_min) AS arr_min
FROM stop_times AS dep
JOIN stop_times AS arr
  ON arr.train_id = dep.train_id AND arr.seq > dep.seq AND arr.station_id = :to_id
JOIN trains AS t ON t.id = dep.train_id
JOIN stations AS origin ON origin.id = t.origin_id
JOIN stations AS dest ON dest.id = t.dest_id
WHERE dep.station_id = :from_id AND dep.dep_min >= :min_dep
"""


@dataclass
class TrainOption:
    """A direct train trip from one station to another station on one service date."""

    number: str
    departs: str
    arrives: str
    duration_min: int
    kind: TripKind
    ac: bool
    cars: int
    ladies_special: bool
    origin: str
    destination: str
    service_date: str
    platform: str | None


def next_trains(
    conn: sqlite3.Connection,
    from_id: str,
    to_id: str,
    *,
    when: datetime,
    type: Literal["any", "fast", "slow"] = "any",
    ac: Literal["any", "yes", "no"] = "any",
    limit: int = 5,
) -> tuple[list[TrainOption], list[str]]:
    """Return the next direct trains after a time, in order of departure, and warnings.

    A time without a time zone is a time in India.
    """
    when = _to_ist(when)
    holidays = _holidays(conn)
    paths = _branch_paths(conn)
    trips: list[tuple[datetime, TrainOption]] = []
    for service_date, min_dep in _search_windows(when):
        kind_of_day = day_kind(service_date, holidays)
        for row in conn.execute(
            _TRIP_QUERY, {"from_id": from_id, "to_id": to_id, "min_dep": min_dep}
        ):
            if not runs_on(row["days"], kind_of_day):
                continue
            option = _option(conn, row, service_date, paths[row["line_id"]])
            if _matches(option, type, ac):
                trips.append((_departure_time(service_date, row["dep_min"]), option))
    trips.sort(key=lambda trip: trip[0])
    options = [option for _, option in trips[:limit]]
    warnings = _stale_warnings(meta(conn), when.date())
    if not options:
        warnings = _change_hints(conn, from_id, to_id, paths) + warnings
    return options, warnings


def _to_ist(when: datetime) -> datetime:
    return when.replace(tzinfo=IST) if when.tzinfo is None else when.astimezone(IST)


def _search_windows(when: datetime) -> list[tuple[date, int]]:
    # A train that leaves after midnight belongs to the service day before, with minutes >= 1440.
    # The next service day fills the result when the night gap leaves too few trains.
    today = when.date()
    minute = when.hour * 60 + when.minute
    one_day = timedelta(days=1)
    return [
        (today - one_day, minute + _MINUTES_PER_DAY),
        (today, minute),
        (today + one_day, 0),
    ]


def _holidays(conn: sqlite3.Connection) -> set[date]:
    return {date.fromisoformat(row["date"]) for row in conn.execute("SELECT date FROM holidays")}


def _branch_paths(conn: sqlite3.Connection) -> BranchPaths:
    branches: dict[str, dict[str, list[str]]] = {}
    for row in conn.execute(
        "SELECT line_id, branch, station_id FROM line_stations ORDER BY line_id, branch, seq"
    ):
        line = branches.setdefault(row["line_id"], {})
        line.setdefault(row["branch"], []).append(row["station_id"])
    # The other branches continue from the last station of the main branch.
    return {
        line_id: [
            stations if name == _MAIN_BRANCH else line.get(_MAIN_BRANCH, []) + stations
            for name, stations in line.items()
        ]
        for line_id, line in branches.items()
    }


def _option(
    conn: sqlite3.Connection, row: sqlite3.Row, service_date: date, paths: list[list[str]]
) -> TrainOption:
    weekend = service_date.weekday() >= _SATURDAY
    return TrainOption(
        number=row["number"],
        departs=fmt_min(row["dep_min"]),
        arrives=fmt_min(row["arr_min"]),
        duration_min=row["arr_min"] - row["dep_min"],
        kind=_trip_kind(conn, row, paths),
        ac=bool(row["ac"]) and not (weekend and row["non_ac_at_weekends"]),
        cars=row["cars"],
        ladies_special=bool(row["ladies_special"]),
        origin=row["origin"],
        destination=row["destination"],
        service_date=service_date.isoformat(),
        platform=row["platform"],
    )


def _trip_kind(conn: sqlite3.Connection, row: sqlite3.Row, paths: list[list[str]]) -> TripKind:
    served = {
        stop["station_id"]
        for stop in conn.execute(
            "SELECT station_id FROM stop_times WHERE train_id = ? AND seq > ? AND seq < ?",
            (row["id"], row["from_seq"], row["to_seq"]),
        )
    }
    skipped = _stations_between(paths, row["from_id"], row["to_id"]) - served
    return "fast" if skipped else "slow"


def _stations_between(paths: list[list[str]], first: str, second: str) -> set[str]:
    for path in paths:
        if first in path and second in path:
            low, high = sorted((path.index(first), path.index(second)))
            return set(path[low + 1 : high])
    return set()


def _matches(option: TrainOption, kind: str, ac: str) -> bool:
    kind_ok = kind in ("any", option.kind)
    ac_ok = ac == "any" or (ac == "yes") == option.ac
    return kind_ok and ac_ok


def _departure_time(service_date: date, dep_min: int) -> datetime:
    return datetime.combine(service_date, time()) + timedelta(minutes=dep_min)


def _stale_warnings(info: dict[str, str], day: date) -> list[str]:
    warnings = []
    age_days = (day - date.fromisoformat(info["built_at"])).days
    if age_days > _STALE_AFTER_DAYS:
        warnings.append(f"The timetable data is {age_days} days old. Train times may have changed.")
    valid_until = info.get("timetable_valid_until", "")
    if valid_until and day > date.fromisoformat(valid_until):
        warnings.append(
            f"The timetable is valid until {valid_until}. Train times may have changed."
        )
    return warnings


def _change_hints(
    conn: sqlite3.Connection, from_id: str, to_id: str, paths: BranchPaths
) -> list[str]:
    junction = _junction(paths, from_id, to_id)
    if junction is None:
        return []
    from_name, to_name, junction_name = (
        _station_name(conn, station_id) for station_id in (from_id, to_id, junction)
    )
    return [f"No direct train between {from_name} and {to_name}. Change at {junction_name}."]


def _junction(paths: BranchPaths, from_id: str, to_id: str) -> str | None:
    for line_paths in paths.values():
        from_paths = [path for path in line_paths if from_id in path]
        to_paths = [path for path in line_paths if to_id in path]
        if not from_paths or not to_paths or any(to_id in path for path in from_paths):
            continue
        shared = _shared_start(from_paths[0], to_paths[0])
        if shared:
            return shared[-1]
    return None


def _shared_start(first: list[str], second: list[str]) -> list[str]:
    return [
        a for a, _ in takewhile(lambda pair: pair[0] == pair[1], zip(first, second, strict=False))
    ]


def _station_name(conn: sqlite3.Connection, station_id: str) -> str:
    return conn.execute("SELECT name FROM stations WHERE id = ?", (station_id,)).fetchone()["name"]
