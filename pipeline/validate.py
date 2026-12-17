"""Check the SQLite timetable file for data errors.

Usage:
    python -m pipeline.validate DB [--expected-trains N]
"""

import argparse
import sqlite3
import sys
from pathlib import Path

REQUIRED_META_KEYS = (
    "timetable_effective",
    "timetable_valid_until",
    "built_at",
    "source_pdfs",
    "schema_version",
)
DIRECTIONS = ("UP", "DN")
TRAIN_COUNT_TOLERANCE = 0.25


def validate(db: Path, expected_trains: int | None = None) -> list[str]:
    """Return one message for each problem in the file. An empty list means no problem.

    Args:
        db: The SQLite file to check.
        expected_trains: The train count from the importer. Skip the count check if None.
    """
    connection = sqlite3.connect(db)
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
    problems = []
    previous: dict[int, int] = {}
    rows = db.execute(
        "SELECT t.number, s.train_id, s.seq, s.arr_min, s.dep_min FROM stop_times s"
        " JOIN trains t ON t.id = s.train_id ORDER BY s.train_id, s.seq"
    )
    reported: set[int] = set()
    for number, train_id, seq, arr, dep in rows:
        for minute in (arr, dep):
            if minute is None:
                continue
            if train_id not in reported and minute < previous.get(train_id, minute):
                problems.append(f"train {number}: decreasing time at stop {seq}")
                reported.add(train_id)
            previous[train_id] = minute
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
    present = {key for (key,) in db.execute("SELECT key FROM meta")}
    return [f"meta key missing: {key}" for key in REQUIRED_META_KEYS if key not in present]


def _check_train_count(db: sqlite3.Connection, expected: int) -> list[str]:
    count = db.execute("SELECT COUNT(*) FROM trains").fetchone()[0]
    if abs(count - expected) > expected * TRAIN_COUNT_TOLERANCE:
        return [f"train count {count} is not within 25% of the expected {expected}"]
    return []


def main(argv: list[str] | None = None) -> None:
    """Run the checks. Exit with code 1 if there is a problem."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db", type=Path)
    parser.add_argument("--expected-trains", type=int, help="train count from the importer")
    args = parser.parse_args(argv)
    problems = validate(args.db, args.expected_trains)
    for problem in problems:
        print(problem)
    if problems:
        sys.exit(1)
    print("no problems found")


if __name__ == "__main__":
    main()
