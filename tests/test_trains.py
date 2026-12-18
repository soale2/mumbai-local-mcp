import sqlite3
from contextlib import closing
from datetime import datetime

import pytest

from mumbai_local_mcp.db import open_db
from mumbai_local_mcp.timeutil import IST
from mumbai_local_mcp.trains import has_direct_train, next_trains

MONDAY_EVENING = datetime(2026, 12, 21, 18, 0, tzinfo=IST)


def at(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=IST)


@pytest.fixture
def changed_db(fixture_db_path, tmp_path):
    """Return a function that applies a statement to a copy of the database and opens the copy."""
    path = tmp_path / "changed.sqlite"
    path.write_bytes(fixture_db_path.read_bytes())
    connections = []

    def change(statement):
        with closing(sqlite3.connect(path)) as writable:
            writable.execute(statement)
            writable.commit()
        connections.append(open_db(path))
        return connections[-1]

    yield change
    for connection in connections:
        connection.close()


def test_next_trains_returns_trains_in_departure_order_after_the_time(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=MONDAY_EVENING)
    assert [(o.number, o.service_date, o.departs) for o in options] == [
        ("90006", "2026-12-21", "11:50 pm"),
        ("90001", "2026-12-22", "5:00 am"),
        ("90002", "2026-12-22", "5:10 am"),
        ("90004", "2026-12-22", "6:40 am"),
        ("90006", "2026-12-22", "11:50 pm"),
    ]


def test_next_trains_fast_filter_returns_only_fast_trains(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 21, 4), type="fast")
    assert options
    assert all(o.kind == "fast" for o in options)


def test_next_trains_slow_filter_excludes_fast_trains(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 21, 4), type="slow")
    assert {o.number for o in options} == {"90001", "90004"}


def test_trip_kind_depends_on_skipped_stations_between_the_two_stations(conn):
    options, _ = next_trains(conn, "thane", "dombivli", when=at(2026, 12, 21, 5))
    kinds = {o.number: o.kind for o in options}
    assert (kinds["90002"], kinds["90001"]) == ("fast", "slow")


def test_next_trains_direction_never_returns_down_trains(conn):
    options, _ = next_trains(conn, "kalyan", "csmt", when=at(2026, 12, 21, 5))
    assert options
    assert {o.number for o in options} == {"90003"}


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        (at(2026, 12, 20, 6, 55), True),
        (at(2026, 12, 25, 6, 55), True),
        (at(2026, 12, 21, 6, 55), False),
    ],
    ids=["sunday", "holiday", "monday"],
)
def test_next_trains_sunday_only_train_runs_on_sundays_and_holidays(conn, when, expected):
    options, _ = next_trains(conn, "csmt", "kalyan", when=when)
    assert ("90005" in {o.number for o in options}) is expected


def test_next_trains_late_train_arrives_after_midnight_on_same_service_date(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 21, 23, 45))
    first = options[0]
    assert (first.number, first.arrives, first.service_date) == ("90006", "1:20 am", "2026-12-21")


def test_next_trains_after_midnight_finds_previous_service_day_train_mid_route(conn):
    options, _ = next_trains(conn, "thane", "kalyan", when=at(2026, 12, 22, 0, 30))
    first = options[0]
    assert (first.number, first.departs, first.service_date) == ("90006", "12:35 am", "2026-12-21")


def test_next_trains_night_gap_rolls_over_to_morning_of_same_calendar_day(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 22, 2), limit=3)
    assert [(o.number, o.service_date) for o in options] == [
        ("90001", "2026-12-22"),
        ("90002", "2026-12-22"),
        ("90004", "2026-12-22"),
    ]


def test_next_trains_reports_duration_and_train_details(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=at(2026, 12, 22, 4, 55), limit=1)
    first = options[0]
    assert (first.duration_min, first.ac, first.cars, first.origin, first.destination) == (
        75,
        False,
        12,
        "CSMT",
        "Kalyan",
    )


def test_next_trains_ac_filter_excludes_non_ac_trains(conn):
    options, _ = next_trains(conn, "csmt", "kalyan", when=MONDAY_EVENING, ac="yes")
    assert options == []


def test_next_trains_cross_branch_hint_names_the_junction(conn):
    result = next_trains(conn, "titwala", "badlapur", when=MONDAY_EVENING)
    assert result == ([], ["No direct train between Titwala and Badlapur. Change at Kalyan."])


def test_cross_line_hint_points_to_route(conn):
    result = next_trains(conn, "churchgate", "thane", when=MONDAY_EVENING)
    assert result == (
        [],
        [
            "No direct train between Churchgate and Thane. Use the route tool to plan a change.",
        ],
    )


def test_hint_at_mid_line_branch_names_the_junction(conn):
    _, warnings = next_trains(conn, "panvel", "goregaon", when=MONDAY_EVENING)
    assert warnings == ["No direct train between Panvel and Goregaon. Change at Wadala Road."]


def test_no_change_hint_when_a_filter_removes_the_direct_trains(conn):
    result = next_trains(conn, "goregaon", "panvel", when=MONDAY_EVENING, ac="yes")
    assert result == ([], [])


@pytest.mark.parametrize(
    ("from_id", "to_id", "expected"),
    [
        ("goregaon", "panvel", True),
        ("panvel", "goregaon", False),
        ("churchgate", "thane", False),
    ],
)
def test_has_direct_train_depends_on_the_order_of_the_stations(conn, from_id, to_id, expected):
    assert has_direct_train(conn, from_id, to_id) is expected


@pytest.mark.parametrize(
    ("from_id", "to_id", "expected"),
    [("goregaon", "panvel", "fast"), ("mahim", "kurla", "slow")],
)
def test_fast_slow_across_two_branches(conn, from_id, to_id, expected):
    options, _ = next_trains(conn, from_id, to_id, when=at(2026, 12, 21, 12), limit=1)
    assert [(o.number, o.kind) for o in options] == [("91005", expected)]


def test_train_that_skips_the_junction_is_fast(changed_db):
    conn = changed_db("DELETE FROM stop_times WHERE station_id = 'wadala_road'")
    options, _ = next_trains(conn, "mahim", "kurla", when=at(2026, 12, 21, 12), limit=1)
    assert [(o.number, o.kind) for o in options] == [("91005", "fast")]


@pytest.mark.parametrize(
    ("from_id", "to_id", "expected"),
    [
        ("churchgate", "virar", ("93001", "fast")),
        ("virar", "churchgate", ("93002", "slow")),
    ],
)
def test_fast_slow_on_stations_of_another_line(changed_db, from_id, to_id, expected):
    conn = changed_db("UPDATE trains SET line_id = 'harbour' WHERE line_id = 'western'")
    options, _ = next_trains(conn, from_id, to_id, when=at(2026, 12, 21, 12), limit=1)
    assert [(o.number, o.kind) for o in options] == [expected]


def test_next_trains_names_the_line_of_each_train(conn):
    options, _ = next_trains(conn, "csmt", "kurla", when=at(2026, 12, 21, 4), limit=20)
    lines = {o.number: o.line for o in options}
    assert (lines["90001"], lines["91001"]) == ("Central", "Harbour")


def test_no_change_hint_when_one_line_connects_the_stations_directly(conn):
    # Vashi and Panvel are on different Trans-Harbour branches, but on one Harbour branch.
    result = next_trains(conn, "vashi", "panvel", when=MONDAY_EVENING, ac="yes")
    assert result == ([], [])


@pytest.mark.parametrize(
    ("from_id", "to_id", "expected"),
    [
        ("csmt", "goregaon", ("91003", "slow")),
        ("goregaon", "csmt", ("91004", "fast")),
        ("thane", "panvel", ("92003", "slow")),
        ("panvel", "thane", ("92004", "slow")),
    ],
)
def test_fast_slow_on_mid_line_branch(conn, from_id, to_id, expected):
    options, _ = next_trains(conn, from_id, to_id, when=at(2026, 12, 21, 12), limit=1)
    assert [(o.number, o.kind) for o in options] == [expected]


@pytest.mark.parametrize(
    ("from_id", "to_id", "expected"),
    [
        ("churchgate", "virar", ("93001", "fast")),
        ("virar", "churchgate", ("93002", "slow")),
    ],
)
def test_fast_slow_on_western_line(conn, from_id, to_id, expected):
    options, _ = next_trains(conn, from_id, to_id, when=at(2026, 12, 21, 12), limit=1)
    assert [(o.number, o.kind) for o in options] == [expected]


def test_next_trains_without_warnings_for_current_data(conn):
    _, warnings = next_trains(conn, "csmt", "kalyan", when=MONDAY_EVENING)
    assert warnings == []


def test_stale_warning_when_data_is_older_than_30_days(conn):
    _, warnings = next_trains(conn, "csmt", "kalyan", when=at(2027, 1, 24, 18))
    assert any("may have changed" in w for w in warnings)


def test_valid_until_warning_when_timetable_has_expired(fixture_db_path, tmp_path):
    expired_path = tmp_path / "expired.sqlite"
    expired_path.write_bytes(fixture_db_path.read_bytes())
    with sqlite3.connect(expired_path) as writable:
        writable.execute("UPDATE meta SET value = '2026-12-31' WHERE key = 'timetable_valid_until'")
    conn = open_db(expired_path)
    _, warnings = next_trains(conn, "csmt", "kalyan", when=at(2027, 1, 2, 18))
    conn.close()
    assert warnings == ["The timetable is valid until 2026-12-31. Train times may have changed."]
