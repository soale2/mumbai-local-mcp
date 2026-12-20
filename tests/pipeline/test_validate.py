import sqlite3
from dataclasses import replace

import pytest
from conftest import FIXTURE_JSON, build_fixture_db

from pipeline.model import Stop, load_railview_json
from pipeline.validate import find_warnings, main, validate


def trains_in_both_directions():
    """Return the fixture trains and an UP copy of each DN train.

    The fixture has no UP train on the Kasara branch.
    """
    trains = load_railview_json(FIXTURE_JSON)
    return [*trains, *(replace(t, direction="UP") for t in trains if t.direction == "DN")]


@pytest.fixture
def db_path(tmp_path):
    return build_fixture_db(tmp_path / "snapshot.sqlite", trains_in_both_directions())


@pytest.fixture
def central_only_db_path(tmp_path):
    trains = [train for train in trains_in_both_directions() if train.line == "central"]
    return build_fixture_db(tmp_path / "central.sqlite", trains)


@pytest.fixture
def borivali_train_db_path(tmp_path):
    """Build a file with one Harbour train that continues to Borivali on the Western line."""
    trains = trains_in_both_directions()
    harbour_train = next(
        t for t in trains if t.line == "harbour" and t.stops[-1].station == "Goregaon"
    )
    end = harbour_train.stops[-1].arr
    extended = replace(
        harbour_train,
        number="99999",
        stops=[*harbour_train.stops, Stop("Borivali", end + 12, end + 12)],
    )
    return build_fixture_db(tmp_path / "borivali.sqlite", [*trains, extended])


def change(path, *statements):
    db = sqlite3.connect(path)
    try:
        for statement in statements:
            db.execute(statement)
        db.commit()
    finally:
        db.close()


def test_validate_ok_on_fixture_db(db_path):
    assert validate(db_path) == []


def test_validate_flags_decreasing_times(db_path):
    change(
        db_path, "UPDATE stop_times SET arr_min = 10, dep_min = 10 WHERE train_id = 1 AND seq = 2"
    )
    problems = validate(db_path)
    assert len(problems) == 1
    assert "decreasing" in problems[0]


def test_validate_flags_orphan_station(db_path):
    change(
        db_path,
        "INSERT INTO stations (id, name) VALUES ('atlantis', 'Atlantis')",
        "UPDATE stop_times SET station_id = 'atlantis' WHERE train_id = 1 AND seq = 2",
    )
    assert any("atlantis is not on any line" in problem for problem in validate(db_path))


def test_validate_flags_train_with_one_stop(db_path):
    change(db_path, "DELETE FROM stop_times WHERE train_id = 1 AND seq > 1")
    assert any("fewer than 2 stops" in problem for problem in validate(db_path))


def test_validate_flags_branch_without_direction(db_path):
    change(db_path, "UPDATE trains SET direction = 'DN'")
    assert any("UP" in problem for problem in validate(db_path))


def test_validate_accepts_lines_without_trains(central_only_db_path):
    assert validate(central_only_db_path) == []


def test_validate_flags_file_without_trains(tmp_path):
    path = build_fixture_db(tmp_path / "empty.sqlite", [])
    assert validate(path) == ["the file has no trains"]


def test_find_warnings_names_each_line_without_trains(central_only_db_path):
    assert find_warnings(central_only_db_path) == [
        "warning: line harbour has no trains",
        "warning: line trans_harbour has no trains",
        "warning: line western has no trains",
    ]


def test_find_warnings_is_empty_when_all_lines_have_trains(db_path):
    assert find_warnings(db_path) == []


def test_validate_accepts_a_train_that_continues_on_another_line(borivali_train_db_path):
    assert validate(borivali_train_db_path) == []


def test_find_warnings_names_a_stop_on_another_line(borivali_train_db_path):
    assert find_warnings(borivali_train_db_path) == [
        "warning: train 99999: station borivali is not on line harbour"
    ]


def test_validate_flags_missing_meta_key(db_path):
    change(db_path, "DELETE FROM meta WHERE key = 'built_at'")
    assert any("built_at" in problem for problem in validate(db_path))


def test_validate_accepts_train_count_near_expected(db_path):
    assert validate(db_path, expected_trains=len(trains_in_both_directions())) == []


def test_validate_flags_train_count_far_from_expected(db_path):
    assert any("train count" in problem for problem in validate(db_path, expected_trains=100))


@pytest.mark.parametrize("key", ["built_at", "timetable_valid_until"])
def test_validate_flags_meta_date_that_is_not_a_date(db_path, key):
    change(db_path, f"UPDATE meta SET value = '2027-13-01' WHERE key = '{key}'")
    assert any(key in problem for problem in validate(db_path))


@pytest.mark.parametrize("value", ["NULL", "'2027-13-01'"], ids=["missing", "not_a_date"])
def test_validate_flags_a_line_with_trains_and_no_start_date(db_path, value):
    change(db_path, f"UPDATE lines SET timetable_effective = {value} WHERE id = 'central'")
    problems = validate(db_path)
    assert len(problems) == 1
    assert "line central" in problems[0]


def test_validate_accepts_no_start_date_for_a_line_without_trains(central_only_db_path):
    change(
        central_only_db_path,
        "UPDATE lines SET timetable_effective = NULL WHERE id != 'central'",
    )
    assert validate(central_only_db_path) == []


def test_validate_accepts_empty_valid_until(db_path):
    change(db_path, "UPDATE meta SET value = '' WHERE key = 'timetable_valid_until'")
    assert validate(db_path) == []


def test_validate_does_not_create_a_missing_file(tmp_path):
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(FileNotFoundError):
        validate(missing)
    assert not missing.exists()


def test_main_prints_no_problems_for_a_good_file(db_path, capsys):
    main([str(db_path)])
    assert "no problems found" in capsys.readouterr().out


def test_main_prints_warnings_and_does_not_fail(central_only_db_path, capsys):
    main([str(central_only_db_path)])
    output = capsys.readouterr().out
    assert "warning: line western has no trains" in output
    assert "no problems found" in output


def test_main_exits_1_on_problems(db_path):
    change(db_path, "DELETE FROM meta")
    with pytest.raises(SystemExit) as exit_info:
        main([str(db_path)])
    assert exit_info.value.code == 1
