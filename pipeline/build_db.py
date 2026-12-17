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
from pipeline.model import TrainRecord, load_railview_json

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
PIPELINE_DIR = Path(__file__).parent


class UnknownStation(ValueError):
    """The error for a station name that is not in the line data."""


def slugify(name: str) -> str:
    """Return a station name as a lowercase id with underscores."""
    return re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")


def build_db(
    trains: list[TrainRecord],
    out: Path,
    *,
    lines_yaml: Path,
    aliases_yaml: Path,
    holidays_yaml: Path,
    meta: dict[str, str],
) -> None:
    """Write a new SQLite file with the trains and the line data.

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
            _insert_lines(db, _load_yaml(lines_yaml)["lines"])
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


def _insert_lines(db: sqlite3.Connection, lines: list[dict[str, Any]]) -> None:
    for line in lines:
        db.execute("INSERT INTO lines (id, name) VALUES (?, ?)", (line["id"], line["name"]))
        interchanges = {slugify(name) for name in line["interchanges"]}
        for branch, names in line["branches"].items():
            for seq, name in enumerate(names, start=1):
                station_id = slugify(name)
                db.execute(
                    "INSERT OR IGNORE INTO stations (id, name, interchange) VALUES (?, ?, ?)",
                    (station_id, name, station_id in interchanges),
                )
                db.execute(
                    "INSERT INTO line_stations VALUES (?, ?, ?, ?)",
                    (line["id"], branch, seq, station_id),
                )


def _insert_aliases(db: sqlite3.Connection, aliases: dict[str, list[str]]) -> None:
    for station_id, name in db.execute("SELECT id, name FROM stations").fetchall():
        db.execute("INSERT INTO station_aliases VALUES (?, ?)", (normalize(name), station_id))
    for station_id, spellings in aliases.items():
        for spelling in spellings:
            alias_norm = normalize(spelling)
            try:
                db.execute("INSERT INTO station_aliases VALUES (?, ?)", (alias_norm, station_id))
            except sqlite3.IntegrityError:
                owner = db.execute(
                    "SELECT station_id FROM station_aliases WHERE alias_norm = ?", (alias_norm,)
                ).fetchone()[0]
                # The spelling equals a name of the same station. It adds nothing, so skip it.
                if owner != station_id:
                    raise UnknownStation(
                        f"alias {spelling!r} for {station_id} is already a name of {owner}"
                    ) from None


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
        "--effective", type=date.fromisoformat, required=True, help="timetable start, YYYY-MM-DD"
    )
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
        meta={
            "timetable_effective": args.effective.isoformat(),
            "timetable_valid_until": args.valid_until.isoformat() if args.valid_until else "",
            "built_at": now_ist().date().isoformat(),
            "source_pdfs": args.source_pdfs or args.json.name,
            "schema_version": "1",
        },
    )


if __name__ == "__main__":
    main()
