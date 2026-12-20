"""Check the SQLite timetable file for data errors.

Usage:
    python -m pipeline.validate DB [--expected-trains N]
"""

import argparse
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from itertools import groupby, pairwise
from pathlib import Path

REQUIRED_META_KEYS = (
    "timetable_valid_until",
    "built_at",
    "source_pdfs",
    "schema_version",
)
DATE_META_KEYS = ("timetable_valid_until", "built_at")
DIRECTIONS = ("UP", "DN")
TRAIN_COUNT_TOLERANCE = 0.25


def validate(db: Path, expected_trains: int | None = None) -> list[str]:
    """Return one message for each problem in the file. An empty list means no problem.

    Args:
        db: The SQLite file to check.
        expected_trains: The train count from the importer. Skip the count check if None.
    """
    with _open_read_only(db) as connection:
        problems = [
            *_check_trains_exist(connection),
            *_check_branch_directions(connection),
            *_check_time_order(connection),
            *_check_stations_have_a_line(connection),
            *_check_stop_counts(connection),
            *_check_start_dates(connection),
            *_check_meta(connection),
        ]
        if expected_trains is not None:
            problems.extend(_check_train_count(connection, expected_trains))
        return problems


def find_warnings(db: Path) -> list[str]:
    """Return one message for each condition that can occur in a correct file."""
    with _open_read_only(db) as connection:
        return [*_lines_without_trains(connection), *_stops_on_other_lines(connection)]


@contextmanager
def _open_read_only(db: Path) -> Iterator[sqlite3.Connection]:
    if not db.is_file():
        raise FileNotFoundError(f"database file not found: {db}")
    # Read-only mode never creates a file.
    connection = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    try:
        yield connection
    finally:
        connection.close()


def _lines_without_trains(db: sqlite3.Connection) -> list[str]:
    # A build from some of the PDFs leaves the other lines without trains.
    rows = db.execute(
        "SELECT id FROM lines WHERE id NOT IN (SELECT line_id FROM trains) ORDER BY id"
    )
    return [f"warning: line {line_id} has no trains" for (line_id,) in rows]


def _stops_on_other_lines(db: sqlite3.Connection) -> list[str]:
    # A Harbour train can continue on the Western line to Borivali.
    rows = db.execute(
        "SELECT DISTINCT t.number, t.line_id, s.station_id FROM stop_times s"
        " JOIN trains t ON t.id = s.train_id"
        " WHERE s.station_id IN (SELECT station_id FROM line_stations)"
        " AND s.station_id NOT IN"
        " (SELECT station_id FROM line_stations WHERE line_id = t.line_id)"
        " ORDER BY t.number, s.seq"
    )
    return [
        f"warning: train {number}: station {station} is not on line {line}"
        for number, line, station in rows
    ]


def _check_trains_exist(db: sqlite3.Connection) -> list[str]:
    has_trains = db.execute("SELECT EXISTS (SELECT 1 FROM trains)").fetchone()[0]
    return [] if has_trains else ["the file has no trains"]


def _check_branch_directions(db: sqlite3.Connection) -> list[str]:
    problems = []
    # A build from some of the PDFs leaves the other lines without trains.
    branches = db.execute(
        "SELECT DISTINCT line_id, branch FROM line_stations"
        " WHERE line_id IN (SELECT line_id FROM trains)"
    ).fetchall()
    for line_id, branch in branches:
        for direction in DIRECTIONS:
            count = db.execute(
                "SELECT COUNT(DISTINCT t.id) FROM trains t"
                " JOIN stop_times s ON s.train_id = t.id"
                " JOIN line_stations l ON l.station_id = s.station_id"
                " WHERE t.line_id = ? AND l.line_id = ? AND l.branch = ? AND t.direction = ?",
                (line_id, line_id, branch, direction),
            ).fetchone()[0]
            if count == 0:
                problems.append(f"no {direction} train on branch {line_id}/{branch}")
    return problems


def _check_time_order(db: sqlite3.Connection) -> list[str]:
    rows = db.execute(
        "SELECT t.number, s.seq, s.arr_min, s.dep_min FROM stop_times s"
        " JOIN trains t ON t.id = s.train_id ORDER BY s.train_id, s.seq"
    )
    problems = []
    for number, stops in groupby(rows, key=lambda row: row[0]):
        times = [
            (seq, minute)
            for _, seq, arr, dep in stops
            for minute in (arr, dep)
            if minute is not None
        ]
        for (_, earlier), (seq, later) in pairwise(times):
            if later < earlier:
                problems.append(f"train {number}: decreasing time at stop {seq}")
                break
    return problems


def _check_stations_have_a_line(db: sqlite3.Connection) -> list[str]:
    rows = db.execute(
        "SELECT DISTINCT t.number, s.station_id FROM stop_times s"
        " JOIN trains t ON t.id = s.train_id"
        " WHERE s.station_id NOT IN (SELECT station_id FROM line_stations)"
    )
    return [f"train {number}: station {station} is not on any line" for number, station in rows]


def _check_stop_counts(db: sqlite3.Connection) -> list[str]:
    rows = db.execute(
        "SELECT t.number FROM trains t LEFT JOIN stop_times s ON s.train_id = t.id"
        " GROUP BY t.id HAVING COUNT(s.seq) < 2"
    )
    return [f"train {number}: fewer than 2 stops" for (number,) in rows]


def _check_start_dates(db: sqlite3.Connection) -> list[str]:
    rows = db.execute(
        "SELECT id, timetable_effective FROM lines"
        " WHERE id IN (SELECT line_id FROM trains) ORDER BY id"
    )
    return [
        f"line {line_id}: the timetable start date is not a YYYY-MM-DD date: {value!r}"
        for line_id, value in rows
        if value is None or not _is_iso_date(value)
    ]


def _check_meta(db: sqlite3.Connection) -> list[str]:
    meta = dict(db.execute("SELECT key, value FROM meta"))
    problems = [f"meta key missing: {key}" for key in REQUIRED_META_KEYS if key not in meta]
    for key in DATE_META_KEYS:
        value = meta.get(key)
        # An empty valid-until date means the timetable has no end date.
        if value is None or (value == "" and key == "timetable_valid_until"):
            continue
        if not _is_iso_date(value):
            problems.append(f"meta {key} is not a YYYY-MM-DD date: {value!r}")
    return problems


def _is_iso_date(text: str) -> bool:
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return True


def _check_train_count(db: sqlite3.Connection, expected: int) -> list[str]:
    count = db.execute("SELECT COUNT(*) FROM trains").fetchone()[0]
    if abs(count - expected) > expected * TRAIN_COUNT_TOLERANCE:
        return [
            f"train count {count} is not within {TRAIN_COUNT_TOLERANCE:.0%}"
            f" of the expected {expected}"
        ]
    return []


def main(argv: list[str] | None = None) -> None:
    """Run the checks. Exit with code 1 if there is a problem. A warning is not a problem."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db", type=Path)
    parser.add_argument("--expected-trains", type=int, help="train count from the importer")
    args = parser.parse_args(argv)
    try:
        problems = validate(args.db, args.expected_trains)
        warnings = find_warnings(args.db)
    except FileNotFoundError as exc:
        sys.exit(str(exc))
    for message in [*warnings, *problems]:
        print(message)
    if problems:
        sys.exit(1)
    print("no problems found")


if __name__ == "__main__":
    main()
