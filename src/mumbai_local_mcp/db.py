"""Open the read-only timetable database."""

import os
import sqlite3
from importlib import resources
from pathlib import Path

DB_ENV_VAR = "MUMBAI_LOCAL_DB"


def open_db(path: Path | None = None) -> sqlite3.Connection:
    """Open the timetable database in read-only mode.

    Use the given path first. Then use the path in the environment variable
    MUMBAI_LOCAL_DB. Then use the snapshot in the package.

    Raises:
        FileNotFoundError: The database file does not exist.
    """
    db_path = path or _default_path()
    if not db_path.is_file():
        raise FileNotFoundError(
            f"Timetable database not found at {db_path}. "
            f"Set {DB_ENV_VAR} to a database file, or build the package snapshot."
        )
    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def meta(conn: sqlite3.Connection) -> dict[str, str]:
    """Return the meta table as a dictionary."""
    return {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM meta")}


def line_start_dates(conn: sqlite3.Connection) -> dict[str, str]:
    """Return the start date of the official timetable of each line, by line name."""
    rows = conn.execute(
        "SELECT name, timetable_effective FROM lines WHERE timetable_effective IS NOT NULL"
    )
    return {row["name"]: row["timetable_effective"] for row in rows}


def station_name(conn: sqlite3.Connection, station_id: str) -> str:
    """Return the name of a station."""
    return conn.execute("SELECT name FROM stations WHERE id = ?", (station_id,)).fetchone()["name"]


def _default_path() -> Path:
    from_env = os.environ.get(DB_ENV_VAR)
    if from_env:
        return Path(from_env)
    return Path(str(resources.files("mumbai_local_mcp") / "data" / "snapshot.sqlite"))


def line_paths(conn: sqlite3.Connection) -> dict[tuple[str, str], list[str]]:
    """Return the station ids of each branch in order, by line id and branch name."""
    paths: dict[tuple[str, str], list[str]] = {}
    for row in conn.execute(
        "SELECT line_id, branch, station_id FROM line_paths ORDER BY line_id, branch, seq"
    ):
        paths.setdefault((row["line_id"], row["branch"]), []).append(row["station_id"])
    return paths
