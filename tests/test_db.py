import sqlite3
from pathlib import Path

import pytest

from mumbai_local_mcp import db


def test_open_db_reads_meta(conn):
    assert db.meta(conn)["timetable_effective"] == "2026-06-29"


def test_open_db_is_read_only(conn):
    with pytest.raises(sqlite3.OperationalError):
        conn.execute("DELETE FROM meta")


def test_open_db_uses_env_path(fixture_db_path, monkeypatch):
    monkeypatch.setenv(db.DB_ENV_VAR, str(fixture_db_path))
    connection = db.open_db()
    assert db.meta(connection)["schema_version"] == "1"
    connection.close()


def test_open_db_missing_file_raises_clear_error(tmp_path: Path):
    with pytest.raises(FileNotFoundError, match="Timetable database not found"):
        db.open_db(tmp_path / "missing.sqlite")


def test_open_db_without_path_or_snapshot_raises(monkeypatch):
    monkeypatch.delenv(db.DB_ENV_VAR, raising=False)
    snapshot = Path(db.__file__).parent / "data" / "snapshot.sqlite"
    if snapshot.exists():
        pytest.skip("The package snapshot exists.")
    with pytest.raises(FileNotFoundError, match=db.DB_ENV_VAR):
        db.open_db()


def test_station_name_returns_the_name_of_the_station(conn):
    assert db.station_name(conn, "csmt") == "CSMT"
