import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from mumbai_local_mcp import db
from pipeline.build_db import PIPELINE_DIR, build_db
from pipeline.model import load_railview_json

FIXTURE_JSON = Path(__file__).parent / "fixtures" / "mini_timetable.json"


@pytest.fixture(scope="session")
def fixture_db_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Build the fixture database once per test session."""
    out = tmp_path_factory.mktemp("db") / "fixture.sqlite"
    build_db(
        load_railview_json(FIXTURE_JSON),
        out,
        lines_yaml=PIPELINE_DIR / "lines.yaml",
        aliases_yaml=PIPELINE_DIR / "aliases.yaml",
        holidays_yaml=PIPELINE_DIR / "holidays.yaml",
        meta={
            "timetable_effective": "2026-06-29",
            "timetable_valid_until": "",
            "built_at": "2026-12-15",
            "source_pdfs": "fixture",
            "schema_version": "1",
        },
    )
    return out


@pytest.fixture
def conn(fixture_db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open the fixture database for one test and close it afterwards."""
    connection = db.open_db(fixture_db_path)
    yield connection
    connection.close()
