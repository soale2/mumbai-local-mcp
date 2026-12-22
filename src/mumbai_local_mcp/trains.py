"""Find the next direct trains from one station to another station."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import pairwise
from typing import Literal

from mumbai_local_mcp.blocks import PlacedBlock, Stop
from mumbai_local_mcp.db import line_paths, meta, station_name
from mumbai_local_mcp.timeutil import (
    IST,
    MINUTES_PER_DAY,
    day_kind,
    fmt_min,
    is_weekend,
    runs_on,
)

TripKind = Literal["fast", "slow"]
LinePaths = dict[tuple[str, str], list[str]]

_STALE_AFTER_DAYS = 30

_TRIP_QUERY = """
SELECT dep.train_id, dep.seq AS from_seq, arr.seq AS to_seq,
       t.number, t.line_id, l.name AS line, t.ac, t.non_ac_at_weekends, t.cars, t.days,
       t.ladies_special, origin.name AS origin, dest.name AS destination,
       dep.station_id AS from_id, dep.dep_min, dep.platform,
       arr.station_id AS to_id, COALESCE(arr.arr_min, arr.dep_min) AS arr_min,
       (SELECT group_concat(station_id) FROM (
            SELECT station_id FROM stop_times
            WHERE train_id = dep.train_id AND seq BETWEEN dep.seq AND arr.seq
            ORDER BY seq
        )) AS served
FROM stop_times AS dep
JOIN stop_times AS arr
  ON arr.train_id = dep.train_id AND arr.seq > dep.seq AND arr.station_id = :to_id
JOIN trains AS t ON t.id = dep.train_id
JOIN lines AS l ON l.id = t.line_id
JOIN stations AS origin ON origin.id = t.origin_id
JOIN stations AS dest ON dest.id = t.dest_id
WHERE dep.station_id = :from_id AND dep.dep_min >= :min_dep
"""

_DIRECT_TRAIN_QUERY = """
SELECT EXISTS (
    SELECT 1 FROM stop_times AS dep
    JOIN stop_times AS arr ON arr.train_id = dep.train_id AND arr.seq > dep.seq
    WHERE dep.station_id = :from_id AND arr.station_id = :to_id
)
"""


@dataclass
class TrainOption:
    """A direct train trip from one station to another station on one service date."""

    number: str
    line: str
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
    mega_block: str | None


def next_trains(
    conn: sqlite3.Connection,
    from_id: str,
    to_id: str,
    *,
    when: datetime,
    type: Literal["any", "fast", "slow"] = "any",
    ac: Literal["any", "yes", "no"] = "any",
    limit: int = 5,
    blocks: Sequence[PlacedBlock] = (),
) -> tuple[list[TrainOption], list[str]]:
    """Return the next direct trains after a time, in order of departure.

    Also return the warnings.

    If a mega block affects a train before the rider gets off, mark the train.
    If a mega block stops or cancels a train, leave the train out.

    A time without a time zone is a time in India.
    """
    when = _to_ist(when)
    holidays = _holidays(conn)
    paths = line_paths(conn)
    trips: list[tuple[datetime, sqlite3.Row, date, TrainOption]] = []
    for service_date, min_dep in _search_windows(when):
        kind_of_day = day_kind(service_date, holidays)
        for row in conn.execute(
            _TRIP_QUERY, {"from_id": from_id, "to_id": to_id, "min_dep": min_dep}
        ):
            if not runs_on(row["days"], kind_of_day):
                continue
            option = _train_option(row, service_date, paths)
            if _matches(option, type, ac):
                trips.append(
                    (_departure_time(service_date, row["dep_min"]), row, service_date, option)
                )
    trips.sort(key=lambda trip: trip[0])
    options, block_warnings = _apply_blocks(conn, trips, blocks, limit)
    warnings = block_warnings + _stale_warnings(meta(conn), when.date())
    if not options:
        warnings = _change_hints(conn, from_id, to_id, paths) + warnings
    return options, warnings


def _apply_blocks(
    conn: sqlite3.Connection,
    trips: list[tuple[datetime, sqlite3.Row, date, TrainOption]],
    blocks: Sequence[PlacedBlock],
    limit: int,
) -> tuple[list[TrainOption], list[str]]:
    options: list[TrainOption] = []
    used: dict[str, None] = {}
    removed = 0
    for _, row, service_date, option in trips:
        if len(options) == limit:
            break
        line_blocks = [block for block in blocks if block.line_id == row["line_id"]]
        stops = _stops(conn, row["train_id"]) if line_blocks else []
        ride = stops[row["from_seq"] - 1 : row["to_seq"]]
        until_exit = stops[: row["to_seq"]]
        affecting, stopping = [], []
        for block in line_blocks:
            suspended = block.block.effect == "suspended" and block.affects(ride, service_date)
            if suspended or block.cancels(option.number, stops, service_date):
                stopping.append(block)
            elif block.affects(until_exit, service_date):
                affecting.append(block)
        used.update(dict.fromkeys(block.warning for block in stopping or affecting))
        if stopping:
            removed += 1
            continue
        option.mega_block = "; ".join(block.label for block in affecting) or None
        options.append(option)
    return options, [*used, *_removed_warning(removed)]


def _stops(conn: sqlite3.Connection, train_id: int) -> list[Stop]:
    rows = conn.execute(
        "SELECT station_id, arr_min, dep_min FROM stop_times WHERE train_id = ? ORDER BY seq",
        (train_id,),
    )
    return [(row["station_id"], row["arr_min"], row["dep_min"]) for row in rows]


def _removed_warning(count: int) -> list[str]:
    if count == 0:
        return []
    if count == 1:
        return ["1 train is not in this answer because a mega block stops or cancels it."]
    return [f"{count} trains are not in this answer because a mega block stops or cancels them."]


def has_direct_train(conn: sqlite3.Connection, from_id: str, to_id: str) -> bool:
    """Return true when a train goes from one station to the other on any day, at any time."""
    stations = {"from_id": from_id, "to_id": to_id}
    return bool(conn.execute(_DIRECT_TRAIN_QUERY, stations).fetchone()[0])


def _to_ist(when: datetime) -> datetime:
    return when.replace(tzinfo=IST) if when.tzinfo is None else when.astimezone(IST)


def _search_windows(when: datetime) -> list[tuple[date, int]]:
    # A train that leaves after midnight belongs to the service day before, with minutes >= 1440.
    # The next service day fills the result when the night gap leaves too few trains.
    today = when.date()
    minute = when.hour * 60 + when.minute
    one_day = timedelta(days=1)
    return [
        (today - one_day, minute + MINUTES_PER_DAY),
        (today, minute),
        (today + one_day, 0),
    ]


def _holidays(conn: sqlite3.Connection) -> set[date]:
    return {date.fromisoformat(row["date"]) for row in conn.execute("SELECT date FROM holidays")}


def _train_option(row: sqlite3.Row, service_date: date, paths: LinePaths) -> TrainOption:
    weekend = is_weekend(service_date)
    return TrainOption(
        number=row["number"],
        line=row["line"],
        departs=fmt_min(row["dep_min"]),
        arrives=fmt_min(row["arr_min"]),
        duration_min=row["arr_min"] - row["dep_min"],
        kind=_trip_kind(row, paths),
        ac=bool(row["ac"]) and not (weekend and row["non_ac_at_weekends"]),
        cars=row["cars"],
        ladies_special=bool(row["ladies_special"]),
        origin=row["origin"],
        destination=row["destination"],
        service_date=service_date.isoformat(),
        platform=row["platform"],
        mega_block=None,
    )


def _trip_kind(row: sqlite3.Row, paths: LinePaths) -> TripKind:
    own_paths = _paths_of_line(paths, row["line_id"])
    all_paths = list(paths.values())
    served = row["served"].split(",")
    skips = any(
        _skips_a_station(first, second, own_paths, all_paths) for first, second in pairwise(served)
    )
    return "fast" if skips else "slow"


def _paths_of_line(paths: LinePaths, line_id: str) -> list[list[str]]:
    return [path for (path_line_id, _), path in paths.items() if path_line_id == line_id]


def _skips_a_station(
    first: str, second: str, own_paths: list[list[str]], all_paths: list[list[str]]
) -> bool:
    own_path = _path_with_both(own_paths, first, second)
    if own_path is None and _all_on_paths(own_paths, first, second):
        # The stations are on two branches, so the train went through the junction without a stop.
        return True
    # A train can continue on the stations of another line.
    path = own_path or _path_with_both(all_paths, first, second)
    return path is not None and abs(path.index(first) - path.index(second)) > 1


def _path_with_both(paths: list[list[str]], first: str, second: str) -> list[str] | None:
    return next((path for path in paths if first in path and second in path), None)


def _all_on_paths(paths: list[list[str]], *station_ids: str) -> bool:
    return all(any(station_id in path for path in paths) for station_id in station_ids)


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
    conn: sqlite3.Connection, from_id: str, to_id: str, paths: LinePaths
) -> list[str]:
    one_ride = _path_with_both(list(paths.values()), from_id, to_id) is not None
    if one_ride or has_direct_train(conn, from_id, to_id):
        return []
    from_name, to_name = station_name(conn, from_id), station_name(conn, to_id)
    junction = _junction(paths, from_id, to_id)
    advice = (
        f"Change at {station_name(conn, junction)}."
        if junction
        else "Use the route tool to plan a change."
    )
    return [f"No direct train between {from_name} and {to_name}. {advice}"]


def _junction(paths: LinePaths, from_id: str, to_id: str) -> str | None:
    for line_id in dict.fromkeys(line_id for line_id, _ in paths):
        own_paths = _paths_of_line(paths, line_id)
        from_paths = [path for path in own_paths if from_id in path]
        to_paths = [path for path in own_paths if to_id in path]
        if not from_paths or not to_paths:
            continue
        shared = _shared_start(from_paths[0], to_paths[0])
        if shared:
            return shared[-1]
    return None


def _shared_start(first: list[str], second: list[str]) -> list[str]:
    shared = []
    for first_station, second_station in zip(first, second, strict=False):
        if first_station != second_station:
            break
        shared.append(first_station)
    return shared
