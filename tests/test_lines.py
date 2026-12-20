import sqlite3

import pytest

from mumbai_local_mcp import db
from mumbai_local_mcp.lines import LineNotFound, line_info, resolve_line
from mumbai_local_mcp.names import normalize
from pipeline.build_db import SCHEMA_PATH

_STATIONS = [
    ("csmt", "Chhatrapati Shivaji Maharaj Terminus", 1),
    ("dadar", "Dadar", 1),
    ("thane", "Thane", 0),
    ("kalyan", "Kalyan", 1),
    ("titwala", "Titwala", 0),
    ("kasara", "Kasara", 0),
    ("churchgate", "Churchgate", 0),
]
_LINES = [
    ("central", "Central"),
    ("harbour", "Harbour"),
    ("trans_harbour", "Trans-Harbour"),
    ("western", "Western"),
]
_ALIASES = {
    "central": ["Central", "central", "Main line", "CR"],
    "harbour": ["Harbour", "Harbour line"],
    "trans_harbour": ["Trans-Harbour", "Trans Harbour"],
    "western": ["Western", "WR"],
}
_PATHS = [
    ("central", "main", ["csmt", "dadar", "thane", "kalyan"]),
    ("central", "kasara", ["csmt", "dadar", "thane", "kalyan", "kasara"]),
    ("central", "titwala", ["csmt", "dadar", "thane", "kalyan", "titwala"]),
    ("western", "main", ["churchgate", "dadar"]),
]
_OWN_STATIONS = [
    ("central", "main", ["csmt", "dadar", "thane", "kalyan"]),
    ("central", "kasara", ["kasara"]),
    ("central", "titwala", ["titwala"]),
    ("western", "main", ["churchgate", "dadar"]),
]


def _insert_sequences(conn, table, rows):
    for line_id, branch, station_ids in rows:
        for seq, station_id in enumerate(station_ids):
            conn.execute(
                f"INSERT INTO {table} VALUES (?, ?, ?, ?)", (line_id, branch, seq, station_id)
            )


@pytest.fixture
def conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    for station_id, name, interchange in _STATIONS:
        conn.execute(
            "INSERT INTO stations VALUES (?, NULL, ?, 0, 0, ?)", (station_id, name, interchange)
        )
    conn.executemany("INSERT INTO lines (id, name) VALUES (?, ?)", _LINES)
    for line_id, aliases in _ALIASES.items():
        for alias in aliases:
            conn.execute(
                "INSERT OR IGNORE INTO line_aliases VALUES (?, ?)", (normalize(alias), line_id)
            )
    _insert_sequences(conn, "line_stations", _OWN_STATIONS)
    _insert_sequences(conn, "line_paths", _PATHS)
    return conn


@pytest.mark.parametrize(
    ("query", "line_id"),
    [
        ("western", "western"),
        ("WR", "western"),
        ("harbour line", "harbour"),
        ("trans harbour", "trans_harbour"),
        ("main line", "central"),
        ("Harbor line", "harbour"),
    ],
)
def test_resolve_line_accepts_name_variants(conn, query, line_id):
    assert resolve_line(conn, query) == line_id


def test_resolve_line_raises_with_all_line_names_as_suggestions(conn):
    with pytest.raises(LineNotFound) as error:
        resolve_line(conn, "blue line")
    assert error.value.query == "blue line"
    assert sorted(error.value.suggestions) == ["Central", "Harbour", "Trans-Harbour", "Western"]


@pytest.fixture
def real_lines_conn(fixture_db_path):
    """Open a database that has the line data and the aliases of the server."""
    connection = db.open_db(fixture_db_path)
    yield connection
    connection.close()


@pytest.mark.parametrize(
    "query",
    [
        "uran line",
        "port line",
        "red line",
        "trans harbour railway",
        "line",
        "t",
        "e",
        "a",
        "R",
        "h",
    ],
)
def test_resolve_line_rejects_a_query_that_names_no_line_clearly(real_lines_conn, query):
    with pytest.raises(LineNotFound):
        resolve_line(real_lines_conn, query)


@pytest.mark.parametrize(
    ("query", "line_id"),
    [
        ("Harbor line", "harbour"),
        ("harbor", "harbour"),
        ("harbur", "harbour"),
        ("westen", "western"),
        ("western railway", "western"),
        ("WR line", "western"),
        ("centrel", "central"),
        ("CR line", "central"),
        ("main", "central"),
        ("THB line", "trans_harbour"),
        ("trans", "trans_harbour"),
        ("transharbor", "trans_harbour"),
    ],
)
def test_resolve_line_accepts_a_close_spelling(real_lines_conn, query, line_id):
    assert resolve_line(real_lines_conn, query) == line_id


def test_line_info_returns_line_name(conn):
    info = line_info(conn, "central")
    assert (info.id, info.name) == ("central", "Central")


def test_line_info_lists_branches_in_stored_order(conn):
    assert [b.name for b in line_info(conn, "central").branches] == ["main", "kasara", "titwala"]


def test_branch_starts_at_the_junction_station(conn):
    branches = {b.name: b for b in line_info(conn, "central").branches}
    assert branches["kasara"].starts_at == "Kalyan"
    assert branches["titwala"].starts_at == "Kalyan"


def test_branch_from_the_first_station_has_no_start_junction(conn):
    assert line_info(conn, "central").branches[0].starts_at is None


def test_branch_lists_only_its_own_stations(conn):
    kasara = line_info(conn, "central").branches[1]
    assert [s.name for s in kasara.stations] == ["Kasara"]


def test_station_shows_other_lines_through_an_interchange(conn):
    main = line_info(conn, "central").branches[0]
    dadar = next(s for s in main.stations if s.name == "Dadar")
    assert dadar.interchange is True
    assert dadar.other_lines == ["Western"]


def test_station_on_one_line_has_no_other_lines(conn):
    main = line_info(conn, "central").branches[0]
    thane = next(s for s in main.stations if s.name == "Thane")
    assert thane.other_lines == []


def test_stations_follow_seq_when_rows_are_stored_out_of_order(conn):
    for seq, station_id in [(1, "thane"), (0, "dadar")]:
        conn.execute(
            "INSERT INTO line_stations VALUES ('harbour', 'main', ?, ?)", (seq, station_id)
        )
    stations = line_info(conn, "harbour").branches[0].stations
    assert [s.name for s in stations] == ["Dadar", "Thane"]
