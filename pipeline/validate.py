"""Check the SQLite timetable file for data errors.

Usage:
    python -m pipeline.validate DB [--expected-trains N]
"""

import argparse
import sqlite3
import sys
from datetime import date
from itertools import groupby, pairwise
from pathlib import Path

REQUIRED_META_KEYS = (
    "timetable_effective",
    "timetable_valid_until",
    "built_at",
    "source_pdfs",
    "schema_version",
)
DATE_META_KEYS = ("timetable_effective", "timetable_valid_until", "built_at")
DIRECTIONS = ("UP", "DN")
TRAIN_COUNT_TOLERANCE = 0.25


def validate(db: Path, expected_trains: int | None = None) -> list[str]:
    """Return one message for each problem in the file. An empty list means no problem.

    Args:
        db: The SQLite file to check.
        expected_trains: The train count from the importer. Skip the count check if None.
    """
    if not db.is_file():
        raise FileNotFoundError(f"database file not found: {db}")
    # Read-only mode never creates a file.
    connection = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    try:
        problems = [
            *_check_branch_directions(connection),
            *_check_time_order(connection),
            *_check_station_lines(connection),
            *_check_stop_counts(connection),
            *_check_meta(connection),
        ]
        if expected_trains is not None:
            problems.extend(_check_train_count(connection, expected_trains))
        return problems
    finally:
        connection.close()


def _check_branch_directions(db: sqlite3.Connection) -> list[str]:
    problems = []
    branches = db.execute("SELECT DISTINCT line_id, branch FROM line_stations").fetchall()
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


def _check_station_lines(db: sqlite3.Connection) -> list[str]:
    rows = db.execute(
        "SELECT DISTINCT t.number, s.station_id FROM stop_times s"
        " JOIN trains t ON t.id = s.train_id"
        " WHERE s.station_id NOT IN"
        " (SELECT station_id FROM line_stations WHERE line_id = t.line_id)"
    )
    return [f"train {number}: station {station} is not on the line" for number, station in rows]


def _check_stop_counts(db: sqlite3.Connection) -> list[str]:
    rows = db.execute(
        "SELECT t.number FROM trains t LEFT JOIN stop_times s ON s.train_id = t.id"
        " GROUP BY t.id HAVING COUNT(s.seq) < 2"
    )
    return [f"train {number}: fewer than 2 stops" for (number,) in rows]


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
    """Run the checks. Exit with code 1 if there is a problem."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db", type=Path)
    parser.add_argument("--expected-trains", type=int, help="train count from the importer")
    args = parser.parse_args(argv)
    try:
        problems = validate(args.db, args.expected_trains)
    except FileNotFoundError as exc:
        sys.exit(str(exc))
    for problem in problems:
        print(problem)
    if problems:
        sys.exit(1)
    print("no problems found")


if __name__ == "__main__":
    main()
