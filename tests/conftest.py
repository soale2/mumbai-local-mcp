import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from mumbai_local_mcp import db
from pipeline.build_db import PIPELINE_DIR, build_db
from pipeline.model import TrainRecord, load_railview_json, load_start_dates

FIXTURE_JSON = Path(__file__).parent / "fixtures" / "mini_timetable.json"
FIXTURE_META = {
    "timetable_valid_until": "",
    "built_at": "2026-12-15",
    "source_pdfs": "fixture",
    "schema_version": "2",
}


def build_fixture_db(
    out: Path,
    trains: list[TrainRecord] | None = None,
    meta_overrides: dict[str, str] | None = None,
) -> Path:
    """Build a database file from the fixture trains, or from the given trains."""
    build_db(
        load_railview_json(FIXTURE_JSON) if trains is None else trains,
        out,
        lines_yaml=PIPELINE_DIR / "lines.yaml",
        aliases_yaml=PIPELINE_DIR / "aliases.yaml",
        holidays_yaml=PIPELINE_DIR / "holidays.yaml",
        start_dates=load_start_dates(FIXTURE_JSON),
        meta={**FIXTURE_META, **(meta_overrides or {})},
    )
    return out


@pytest.fixture(scope="session")
def fixture_db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the fixture database once per test session."""
    return build_fixture_db(tmp_path_factory.mktemp("db") / "fixture.sqlite")


@pytest.fixture
def conn(fixture_db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open the fixture database for one test. Close it after the test."""
    connection = db.open_db(fixture_db_path)
    yield connection
    connection.close()
