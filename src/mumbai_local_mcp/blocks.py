"""Read the list of mega blocks and find the trains that each block affects."""

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import yaml

from mumbai_local_mcp import lines, stations
from mumbai_local_mcp.db import line_paths
from mumbai_local_mcp.timeutil import fmt_min

DEFAULT_PATH = Path(__file__).parent / "data" / "mega_blocks.yaml"

_TIME_FORMAT = "%Y-%m-%d %I:%M %p"
_CHOICES = {
    "direction": {"up": "Up", "down": "Down", "both": "Up and Down"},
    "track": {"fast": "fast track", "slow": "slow track", "both": "fast and slow tracks"},
    "effect": {"diverted": "", "suspended": ""},
}
_TEXT_FIELDS = ("line", "from", "to", "summary", "source")
_REQUIRED_FIELDS = (*_TEXT_FIELDS, *_CHOICES, "starts_at", "ends_at")
_OPTIONAL_FIELDS = ("cancelled_trains",)

# A stop of a train: the station id, the arrival and the departure in minutes.
Stop = tuple[str, int | None, int | None]


@dataclass(frozen=True)
class Block:
    """One entry of the list. The times are times in India."""

    line: str
    from_station: str
    to_station: str
    direction: str
    track: str
    effect: str
    starts_at: datetime
    ends_at: datetime
    cancelled_trains: frozenset[str]
    summary: str
    source: str


@dataclass(frozen=True)
class Notices:
    """The contents of the list."""

    checked_dates: frozenset[date]
    blocks: list[Block]


@dataclass(frozen=True)
class PlacedBlock:
    """A block with its place on the line.

    Each hop is a pair of adjacent stations, in the direction that the block affects.
    """

    block: Block
    line_id: str
    line_name: str
    from_name: str
    to_name: str
    hops: frozenset[tuple[str, str]]
    paths: tuple[tuple[str, ...], ...]

    @property
    def label(self) -> str:
        """Return the place and the time of the block as text."""
        block = self.block
        direction = _CHOICES["direction"][block.direction]
        track = _CHOICES["track"][block.track]
        same_day = block.starts_at.date() == block.ends_at.date()
        end = clock_text(block.ends_at) if same_day else moment_text(block.ends_at)
        return (
            f"{self.line_name} line, {self.from_name} to {self.to_name}, {direction}, {track},"
            f" {moment_text(block.starts_at)} to {end}"
        )

    @property
    def warning(self) -> str:
        """Return the warning for a rider."""
        return f"Mega block: {self.label}. {self.block.summary} Notice: {self.block.source}"

    def affects(self, stops: Sequence[Stop], service_date: date) -> bool:
        """Return true when a train of this line goes through the block during its hours."""
        midnight = datetime.combine(service_date, time())
        for (first, first_arr, first_dep), (second, second_arr, second_dep) in pairwise(stops):
            leaves = midnight + timedelta(minutes=_first_value(first_dep, first_arr))
            reaches = midnight + timedelta(minutes=_first_value(second_arr, second_dep))
            in_time = leaves < self.block.ends_at and reaches > self.block.starts_at
            if in_time and not self.hops.isdisjoint(_hops_between(self.paths, first, second)):
                return True
        return False

    def cancels(self, number: str, stops: Sequence[Stop], service_date: date) -> bool:
        """Return true when the notice cancels this run of the train.

        A notice can cancel a train that runs before or after the block on the same day.
        """
        if number not in self.block.cancelled_trains:
            return False
        if service_date == self.block.starts_at.date():
            return True
        # After midnight, a train can belong to the service date before the block.
        midnight = datetime.combine(service_date, time())
        starts = midnight + timedelta(minutes=_first_value(stops[0][2], stops[0][1]))
        ends = midnight + timedelta(minutes=_first_value(stops[-1][1], stops[-1][2]))
        return starts < self.block.ends_at and ends > self.block.starts_at


def load_notices(path: Path | None = None) -> Notices:
    """Read the list of mega blocks.

    Raises:
        ValueError: An entry is not correct. The message names the field.
    """
    document = yaml.safe_load((path or DEFAULT_PATH).read_text(encoding="utf-8"))
    return Notices(
        frozenset(date.fromisoformat(str(day)) for day in document["checked_dates"]),
        [_block(entry) for entry in document["blocks"]],
    )


def place(conn: sqlite3.Connection, blocks: Iterable[Block]) -> list[PlacedBlock]:
    """Find the line and the stations of each block in the timetable.

    Raises:
        ValueError: The line, a station or a cancelled train is not in the timetable.
    """
    return [_place(conn, block) for block in blocks]


def on_date(blocks: Iterable[PlacedBlock], day: date) -> list[PlacedBlock]:
    """Return the blocks that are active at some time on a date."""
    starts = datetime.combine(day, time())
    ends = starts + timedelta(days=1)
    return [b for b in blocks if b.block.starts_at < ends and b.block.ends_at > starts]


def moment_text(moment: datetime) -> str:
    """Return a date and time as text, such as "20 December 11:05 am"."""
    return f"{moment.day} {moment:%B} {clock_text(moment)}"


def clock_text(moment: datetime) -> str:
    """Return a time as 12-hour text."""
    return fmt_min(moment.hour * 60 + moment.minute)


def _block(entry: dict[str, Any]) -> Block:
    _check_fields(entry)
    starts_at, ends_at = _moment(entry, "starts_at"), _moment(entry, "ends_at")
    if ends_at <= starts_at:
        raise ValueError("mega block: ends_at must be after starts_at")
    cancelled = entry.get("cancelled_trains", [])
    if not all(isinstance(number, str) for number in cancelled):
        raise ValueError("mega block: put quotes around each number in cancelled_trains")
    return Block(
        line=entry["line"],
        from_station=entry["from"],
        to_station=entry["to"],
        direction=entry["direction"],
        track=entry["track"],
        effect=entry["effect"],
        starts_at=starts_at,
        ends_at=ends_at,
        cancelled_trains=frozenset(cancelled),
        summary=entry["summary"],
        source=entry["source"],
    )


def _check_fields(entry: dict[str, Any]) -> None:
    unknown = entry.keys() - {*_REQUIRED_FIELDS, *_OPTIONAL_FIELDS}
    missing = set(_REQUIRED_FIELDS) - entry.keys()
    if unknown or missing:
        raise ValueError(f"mega block: missing {sorted(missing)}, unknown {sorted(unknown)}")
    for field in _TEXT_FIELDS:
        if not isinstance(entry[field], str) or not entry[field].strip():
            raise ValueError(f"mega block: {field} must be text")
    for field, choices in _CHOICES.items():
        if entry[field] not in choices:
            raise ValueError(f"mega block: {field} must be one of {', '.join(choices)}")
    if not entry["source"].startswith("https://"):
        raise ValueError("mega block: source must be a link that starts with https://")


def _moment(entry: dict[str, Any], field: str) -> datetime:
    try:
        return datetime.strptime(str(entry[field]), _TIME_FORMAT)
    except ValueError:
        raise ValueError(
            f"mega block: {field} must look like 2026-12-20 11:05 am, not {entry[field]}"
        ) from None


def _place(conn: sqlite3.Connection, block: Block) -> PlacedBlock:
    try:
        line_id = lines.resolve_line(conn, block.line)
        first = stations.resolve(conn, block.from_station)
        last = stations.resolve(conn, block.to_station)
    except (lines.LineNotFound, stations.StationNotFound, stations.AmbiguousStation) as error:
        raise ValueError(f"mega block: {error}") from error
    paths = tuple(
        tuple(path) for (path_line, _), path in line_paths(conn).items() if path_line == line_id
    )
    down = _down_hops(paths, first.id, last.id)
    if not down:
        raise ValueError(
            f"mega block: {block.from_station} to {block.to_station}"
            f" is not a part of one branch of the {block.line} line"
        )
    _check_cancelled_trains(conn, block, line_id)
    up = {(second, first_id) for first_id, second in down}
    hops = {"down": down, "up": up, "both": down | up}[block.direction]
    name = conn.execute("SELECT name FROM lines WHERE id = ?", (line_id,)).fetchone()["name"]
    return PlacedBlock(block, line_id, name, first.name, last.name, frozenset(hops), paths)


def _check_cancelled_trains(conn: sqlite3.Connection, block: Block, line_id: str) -> None:
    numbers = {
        row["number"]
        for row in conn.execute("SELECT number FROM trains WHERE line_id = ?", (line_id,))
    }
    unknown = sorted(block.cancelled_trains - numbers)
    if unknown:
        raise ValueError(f"mega block: no {block.line} train has the number {', '.join(unknown)}")


def _down_hops(paths: Iterable[Sequence[str]], first: str, last: str) -> set[tuple[str, str]]:
    # Down trains go in the order of the stations on the path.
    hops: set[tuple[str, str]] = set()
    for path in paths:
        if first in path and last in path:
            start, end = sorted((path.index(first), path.index(last)))
            hops.update(pairwise(path[start : end + 1]))
    return hops


def _hops_between(paths: Iterable[Sequence[str]], first: str, second: str) -> list[tuple[str, str]]:
    # A fast train goes through the stations that it skips.
    for path in paths:
        if first in path and second in path:
            start, end = path.index(first), path.index(second)
            if start <= end:
                return list(pairwise(path[start : end + 1]))
            return list(pairwise(path[end : start + 1][::-1]))
    return []


def _first_value(*minutes: int | None) -> int:
    return next(minute for minute in minutes if minute is not None)
