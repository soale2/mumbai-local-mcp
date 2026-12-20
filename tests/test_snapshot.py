"""Check the database that the package includes."""

import contextlib
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
import yaml

from mumbai_local_mcp import db
from mumbai_local_mcp.trains import next_trains
from pipeline.build_db import PIPELINE_DIR
from pipeline.validate import validate

SNAPSHOT = Path(db.__file__).parent / "data" / "snapshot.sqlite"


@pytest.fixture
def snapshot(monkeypatch: pytest.MonkeyPatch) -> Iterator[sqlite3.Connection]:
    """Open the database as a user without MUMBAI_LOCAL_DB does."""
    monkeypatch.delenv(db.DB_ENV_VAR, raising=False)
    with contextlib.closing(db.open_db()) as connection:
        yield connection


def test_snapshot_has_no_problems():
    assert validate(SNAPSHOT) == []


def test_snapshot_has_the_holidays_in_the_yaml_file(snapshot):
    holidays = yaml.safe_load((PIPELINE_DIR / "holidays.yaml").read_text(encoding="utf-8"))
    rows = snapshot.execute("SELECT date, name FROM holidays")
    assert {tuple(row) for row in rows} == {(str(day["date"]), day["name"]) for day in holidays}


def test_snapshot_has_the_start_date_of_each_railway_pdf(snapshot):
    assert db.line_start_dates(snapshot) == {
        "Central": "2024-10-05",
        "Harbour": "2026-05-01",
        "Trans-Harbour": "2024-01-13",
        "Western": "2026-09-01",
    }


# A person can find each of these departures in the railway PDFs.
@pytest.mark.parametrize(
    ("number", "from_id", "to_id", "departs"),
    [
        ("97118", "thane", "csmt", "6:00 pm"),
        ("95740", "thane", "csmt", "6:02 pm"),
        ("95330", "thane", "csmt", "6:06 pm"),
        ("95010", "thane", "csmt", "6:11 pm"),
        ("90739", "churchgate", "virar", "6:14 pm"),
        ("94113", "churchgate", "virar", "6:22 pm"),
        ("98906", "goregaon", "panvel", "9:30 am"),
    ],
)
def test_departure_agrees_with_the_railway_pdf(snapshot, number, from_id, to_id, departs):
    monday = datetime.strptime(f"2026-12-21 {departs}", "%Y-%m-%d %I:%M %p")
    trains, _ = next_trains(snapshot, from_id, to_id, when=monday)
    assert (number, departs) in [(train.number, train.departs) for train in trains]


def test_holiday_uses_the_sunday_timetable(snapshot):
    christmas = datetime(2026, 12, 25, 18, 0)
    trains, _ = next_trains(snapshot, "thane", "csmt", when=christmas)
    assert trains
    assert "97118" not in [train.number for train in trains]
