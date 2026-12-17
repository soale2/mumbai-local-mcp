import sqlite3
from dataclasses import replace

import pytest
from conftest import FIXTURE_JSON, build_fixture_db

from pipeline.model import load_railview_json
from pipeline.validate import main, validate


def trains_in_both_directions():
    """Return the fixture trains and an UP copy of each DN train.

    The fixture has no UP train on the Kasara branch.
    """
    trains = load_railview_json(FIXTURE_JSON)
    return [*trains, *(replace(t, direction="UP") for t in trains if t.direction == "DN")]


@pytest.fixture
def db_path(tmp_path):
    return build_fixture_db(tmp_path / "snapshot.sqlite", trains_in_both_directions())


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
    problems = validate(db_path)
    assert any("atlantis" in problem for problem in problems)


def test_validate_flags_train_with_one_stop(db_path):
    change(db_path, "DELETE FROM stop_times WHERE train_id = 1 AND seq > 1")
    assert any("fewer than 2 stops" in problem for problem in validate(db_path))


def test_validate_flags_branch_without_direction(db_path):
    change(db_path, "UPDATE trains SET direction = 'DN'")
    assert any("UP" in problem for problem in validate(db_path))


def test_validate_flags_missing_meta_key(db_path):
    change(db_path, "DELETE FROM meta WHERE key = 'built_at'")
    assert any("built_at" in problem for problem in validate(db_path))


def test_validate_accepts_train_count_near_expected(db_path):
    assert validate(db_path, expected_trains=len(trains_in_both_directions())) == []


def test_validate_flags_train_count_far_from_expected(db_path):
    assert any("train count" in problem for problem in validate(db_path, expected_trains=100))


@pytest.mark.parametrize("key", ["timetable_effective", "built_at", "timetable_valid_until"])
def test_validate_flags_meta_date_that_is_not_a_date(db_path, key):
    change(db_path, f"UPDATE meta SET value = '2027-13-01' WHERE key = '{key}'")
    assert any(key in problem for problem in validate(db_path))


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


def test_main_exits_1_on_problems(db_path):
    change(db_path, "DELETE FROM meta")
    with pytest.raises(SystemExit) as exit_info:
        main([str(db_path)])
    assert exit_info.value.code == 1
