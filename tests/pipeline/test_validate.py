import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from pipeline.build_db import build_db
from pipeline.model import Stop, load_railview_json
from pipeline.validate import main, validate

PIPELINE = Path(__file__).parents[2] / "pipeline"
FIXTURE = Path(__file__).parents[1] / "fixtures" / "mini_timetable.json"
META = {
    "timetable_effective": "2026-06-29",
    "timetable_valid_until": "",
    "built_at": "2026-12-17",
    "source_pdfs": "mini_timetable.json",
    "schema_version": "1",
}


def add_karjat_train(trains):
    """Add a DN train that ends on the Karjat branch, because the fixture has none."""
    base = next(t for t in trains if t.number == "90002")
    last = base.stops[-1].dep
    stops = [*base.stops, Stop("Ulhasnagar", last + 4, last + 4)]
    return [*trains, replace(base, number="90100", stops=stops)]


def both_directions(trains):
    """Add an UP copy of each DN train, because the fixture has one UP train only."""
    return [*trains, *(replace(t, direction="UP") for t in trains if t.direction == "DN")]


@pytest.fixture
def db_path(tmp_path):
    out = tmp_path / "snapshot.sqlite"
    build_db(
        both_directions(add_karjat_train(load_railview_json(FIXTURE))),
        out,
        lines_yaml=PIPELINE / "lines.yaml",
        aliases_yaml=PIPELINE / "aliases.yaml",
        holidays_yaml=PIPELINE / "holidays.yaml",
        meta=META,
    )
    return out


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


def test_validate_checks_expected_train_count(db_path):
    assert validate(db_path, expected_trains=13) == []
    assert any("train count" in problem for problem in validate(db_path, expected_trains=100))


def test_main_exits_1_on_problems(db_path):
    change(db_path, "DELETE FROM meta")
    with pytest.raises(SystemExit) as exit_info:
        main([str(db_path)])
    assert exit_info.value.code == 1
