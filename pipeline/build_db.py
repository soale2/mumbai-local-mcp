"""Build the SQLite timetable file from train records and line data."""

import argparse
import contextlib
import re
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from mumbai_local_mcp.names import normalize
from mumbai_local_mcp.timeutil import now_ist
from pipeline.model import TrainRecord, load_railview_json, load_start_dates

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
PIPELINE_DIR = Path(__file__).parent


class UnknownStation(ValueError):
    """The error for a station name that is not in the line data."""


def slugify(name: str) -> str:
    """Return a station name as a lowercase id with underscores."""
    without_apostrophes = name.casefold().replace("'", "")
    return re.sub(r"[^a-z0-9]+", "_", without_apostrophes).strip("_")


def build_db(
    trains: list[TrainRecord],
    out: Path,
    *,
    lines_yaml: Path,
    aliases_yaml: Path,
    holidays_yaml: Path,
    meta: dict[str, str],
    start_dates: dict[str, str] | None = None,
) -> None:
    """Write a new SQLite file with the trains and the line data.

    start_dates gives the timetable start date of each line, by line id.
    Replace the old file only after the new file is complete.
    If the build fails, the old file stays as it was.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_name(out.name + ".tmp")
    temp.unlink(missing_ok=True)
    try:
        with contextlib.closing(sqlite3.connect(temp)) as db:
            db.execute("PRAGMA foreign_keys = ON")
            db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            _insert_lines(db, _load_yaml(lines_yaml)["lines"], start_dates or {})
            _insert_aliases(db, _load_yaml(aliases_yaml))
            _insert_holidays(db, _load_yaml(holidays_yaml))
            station_ids = _station_ids_by_alias(db)
            for train in trains:
                _insert_train(db, train, station_ids)
            db.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", meta.items())
            db.commit()
        temp.replace(out)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _insert_lines(
    db: sqlite3.Connection, lines: list[dict[str, Any]], start_dates: dict[str, str]
) -> None:
    for line in lines:
        db.execute(
            "INSERT INTO lines (id, name, timetable_effective) VALUES (?, ?, ?)",
            (line["id"], line["name"], start_dates.get(line["id"])),
        )
        _insert_line_aliases(db, line)
        interchanges = {slugify(name) for name in line["interchanges"]}
        paths: dict[str, list[str]] = {}
        for branch, spec in line["branches"].items():
            station_ids = [slugify(name) for name in spec["stations"]]
            for name, station_id in zip(spec["stations"], station_ids, strict=True):
                _insert_station(db, station_id, name, station_id in interchanges)
            _insert_sequence(db, "line_stations", line["id"], branch, station_ids)
            paths[branch] = _branch_start(line["id"], branch, spec.get("from"), paths) + station_ids
            _insert_sequence(db, "line_paths", line["id"], branch, paths[branch])


def _insert_line_aliases(db: sqlite3.Connection, line: dict[str, Any]) -> None:
    for spelling in [line["id"], line["name"], *line["aliases"]]:
        owner = _add_alias(db, "line_aliases", "line_id", normalize(spelling), line["id"])
        if owner != line["id"]:
            raise ValueError(
                f"line alias {spelling!r} for {line['id']} is already a name of {owner}"
            )


def _insert_station(db: sqlite3.Connection, station_id: str, name: str, interchange: bool) -> None:
    # A station on more than one line is an interchange if one of its lines says so.
    db.execute(
        "INSERT INTO stations (id, name, interchange) VALUES (?, ?, ?)"
        " ON CONFLICT (id) DO UPDATE SET interchange = interchange OR excluded.interchange",
        (station_id, name, interchange),
    )


def _insert_sequence(
    db: sqlite3.Connection, table: str, line_id: str, branch: str, station_ids: list[str]
) -> None:
    db.executemany(
        f"INSERT INTO {table} (line_id, branch, seq, station_id) VALUES (?, ?, ?, ?)",
        [(line_id, branch, seq, station_id) for seq, station_id in enumerate(station_ids, 1)],
    )


def _branch_start(
    line_id: str, branch: str, start_name: str | None, paths: dict[str, list[str]]
) -> list[str]:
    if start_name is None:
        return []
    start_id = slugify(start_name)
    for path in paths.values():
        if start_id in path:
            return path[: path.index(start_id) + 1]
    raise UnknownStation(
        f"branch {branch} of line {line_id} starts from {start_name!r}."
        " That station is not on an earlier branch of the line."
    )


def _insert_aliases(db: sqlite3.Connection, aliases: dict[str, list[str]]) -> None:
    for station_id, name in db.execute("SELECT id, name FROM stations").fetchall():
        db.execute("INSERT INTO station_aliases VALUES (?, ?)", (normalize(name), station_id))
    for station_id, spellings in aliases.items():
        for spelling in spellings:
            owner = _add_alias(db, "station_aliases", "station_id", normalize(spelling), station_id)
            if owner != station_id:
                raise UnknownStation(
                    f"alias {spelling!r} for {station_id} is already a name of {owner}"
                )


def _add_alias(
    db: sqlite3.Connection, table: str, owner_column: str, alias_norm: str, owner_id: str
) -> str:
    # A spelling can equal another name of the same owner. It adds nothing, so keep the old row.
    db.execute(f"INSERT OR IGNORE INTO {table} VALUES (?, ?)", (alias_norm, owner_id))
    query = f"SELECT {owner_column} FROM {table} WHERE alias_norm = ?"
    return db.execute(query, (alias_norm,)).fetchone()[0]


def _insert_holidays(db: sqlite3.Connection, holidays: list[dict[str, Any]]) -> None:
    db.executemany(
        "INSERT INTO holidays (date, name) VALUES (?, ?)",
        [(str(item["date"]), item["name"]) for item in holidays],
    )


def _station_ids_by_alias(db: sqlite3.Connection) -> dict[str, str]:
    return dict(db.execute("SELECT alias_norm, station_id FROM station_aliases"))


def _resolve_station(name: str, station_ids: dict[str, str]) -> str:
    try:
        return station_ids[normalize(name)]
    except KeyError:
        raise UnknownStation(name) from None


def _insert_train(db: sqlite3.Connection, train: TrainRecord, station_ids: dict[str, str]) -> None:
    resolved = [_resolve_station(stop.station, station_ids) for stop in train.stops]
    changes_at = (
        _resolve_station(train.direction_changes_at, station_ids)
        if train.direction_changes_at
        else None
    )
    cursor = db.execute(
        "INSERT INTO trains (number, code, line_id, direction, direction_changes_at, ac,"
        " non_ac_at_weekends, cars, days, ladies_special, origin_id, dest_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            train.number,
            train.code,
            train.line,
            train.direction,
            changes_at,
            train.ac,
            train.non_ac_at_weekends,
            train.cars,
            train.days,
            train.ladies_special,
            resolved[0],
            resolved[-1],
        ),
    )
    db.executemany(
        "INSERT INTO stop_times VALUES (?, ?, ?, ?, ?, NULL)",
        [
            (cursor.lastrowid, seq, station_id, stop.arr, stop.dep)
            for seq, (station_id, stop) in enumerate(
                zip(resolved, train.stops, strict=True), start=1
            )
        ],
    )


def main(argv: list[str] | None = None) -> None:
    """Run the command line tool."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, required=True, help="rail-view JSON file")
    parser.add_argument("--out", type=Path, required=True, help="SQLite file to write")
    parser.add_argument(
        "--valid-until", type=date.fromisoformat, help="timetable end, YYYY-MM-DD (optional)"
    )
    parser.add_argument("--source-pdfs", help="names of the source PDFs (default: the JSON name)")
    args = parser.parse_args(argv)
    build_db(
        load_railview_json(args.json),
        args.out,
        lines_yaml=PIPELINE_DIR / "lines.yaml",
        aliases_yaml=PIPELINE_DIR / "aliases.yaml",
        holidays_yaml=PIPELINE_DIR / "holidays.yaml",
        start_dates=load_start_dates(args.json),
        meta={
            "timetable_valid_until": args.valid_until.isoformat() if args.valid_until else "",
            "built_at": now_ist().date().isoformat(),
            "source_pdfs": args.source_pdfs or args.json.name,
            "schema_version": "2",
        },
    )


if __name__ == "__main__":
    main()
