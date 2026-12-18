import sqlite3
from collections.abc import Iterator

import pytest

from mumbai_local_mcp.routes import Leg, plan_route
from pipeline.build_db import SCHEMA_PATH

STATIONS = {
    "csmt": "CSMT",
    "byculla": "Byculla",
    "dadar": "Dadar",
    "kurla": "Kurla",
    "thane": "Thane",
    "kalyan": "Kalyan",
    "shahad": "Shahad",
    "titwala": "Titwala",
    "kasara": "Kasara",
    "vithalwadi": "Vithalwadi",
    "badlapur": "Badlapur",
    "karjat": "Karjat",
    "churchgate": "Churchgate",
    "mumbai_central": "Mumbai Central",
    "bandra": "Bandra",
    "island": "Island",
}
CENTRAL_MAIN = ["csmt", "byculla", "dadar", "kurla", "thane", "kalyan"]
LINE_PATHS = {
    ("central", "main"): CENTRAL_MAIN,
    ("central", "kasara"): [*CENTRAL_MAIN, "shahad", "titwala", "kasara"],
    ("central", "karjat"): [*CENTRAL_MAIN, "vithalwadi", "badlapur", "karjat"],
    ("western", "main"): ["churchgate", "mumbai_central", "dadar", "bandra"],
}


@pytest.fixture
def network() -> Iterator[sqlite3.Connection]:
    """Create a small network with two lines that meet at Dadar."""
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    connection.executemany(
        "INSERT INTO stations (id, code, name, lat, lon, interchange) VALUES (?, ?, ?, 0, 0, 0)",
        [(station_id, station_id.upper(), name) for station_id, name in STATIONS.items()],
    )
    connection.executemany(
        "INSERT INTO lines (id, name) VALUES (?, ?)",
        [("central", "Central"), ("western", "Western")],
    )
    connection.executemany(
        "INSERT INTO line_paths (line_id, branch, seq, station_id) VALUES (?, ?, ?, ?)",
        [
            (line_id, branch, seq, station_id)
            for (line_id, branch), path in LINE_PATHS.items()
            for seq, station_id in enumerate(path)
        ],
    )
    yield connection
    connection.close()


def test_route_direct_trip_has_one_leg_and_no_change(network):
    plan = plan_route(network, "thane", "csmt")
    assert plan is not None
    assert [(leg.line, leg.board, leg.alight, leg.stops) for leg in plan.legs] == [
        ("Central", "Thane", "CSMT", 4)
    ]
    assert plan.changes == []
    assert plan.total_stops == 4


def test_route_change_at_dadar_uses_central_then_western(network):
    plan = plan_route(network, "thane", "bandra")
    assert plan is not None
    assert [(leg.line, leg.board, leg.alight, leg.stops) for leg in plan.legs] == [
        ("Central", "Thane", "Dadar", 2),
        ("Western", "Dadar", "Bandra", 1),
    ]
    assert plan.changes == ["Dadar"]
    assert plan.total_stops == 3


def test_route_branch_change_happens_at_kalyan(network):
    plan = plan_route(network, "titwala", "badlapur")
    assert plan is not None
    assert plan.legs == [
        Leg(line="Central", branch="kasara", board="Titwala", alight="Kalyan", stops=2),
        Leg(line="Central", branch="karjat", board="Kalyan", alight="Badlapur", stops=2),
    ]
    assert plan.changes == ["Kalyan"]


def test_route_no_path_returns_none_for_an_unconnected_station(network):
    assert plan_route(network, "thane", "island") is None


def test_trunk_relabel_is_not_a_change(network):
    plan = plan_route(network, "csmt", "kasara")
    assert plan is not None
    assert plan.legs == [
        Leg(line="Central", branch="kasara", board="CSMT", alight="Kasara", stops=8)
    ]
    assert plan.changes == []


def test_route_leg_shows_the_shortest_branch_that_serves_all_its_stations(network):
    plan = plan_route(network, "thane", "csmt")
    assert plan is not None
    assert [leg.branch for leg in plan.legs] == ["main"]


def test_route_prefers_a_change_at_an_interchange_when_the_cost_is_equal(network):
    network.execute("UPDATE stations SET interchange = 1 WHERE id = 'kurla'")
    network.execute("INSERT INTO lines (id, name) VALUES ('harbour', 'Harbour')")
    network.executemany(
        "INSERT INTO line_paths (line_id, branch, seq, station_id)"
        " VALUES ('harbour', 'main', ?, ?)",
        enumerate(["dadar", "kurla", "island"]),
    )
    plan = plan_route(network, "csmt", "island")
    assert plan is not None
    assert plan.changes == ["Kurla"]


@pytest.mark.parametrize(("from_id", "to_id"), [("borivali", "csmt"), ("csmt", "borivali")])
def test_route_changes_at_the_same_station_in_both_directions(conn, from_id, to_id):
    plan = plan_route(conn, from_id, to_id)
    assert plan is not None
    assert plan.changes == ["Dadar"]
