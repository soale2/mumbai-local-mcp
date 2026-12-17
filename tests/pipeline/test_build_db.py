import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from pipeline.build_db import UnknownStation, build_db
from pipeline.model import Stop, load_railview_json

PIPELINE = Path(__file__).parents[2] / "pipeline"
FIXTURE = Path(__file__).parents[1] / "fixtures" / "mini_timetable.json"
META = {
    "timetable_effective": "2026-06-29",
    "timetable_valid_until": "",
    "built_at": "2026-12-17",
    "source_pdfs": "mini_timetable.json",
    "schema_version": "1",
}


def build(trains, out):
    build_db(
        trains,
        out,
        lines_yaml=PIPELINE / "lines.yaml",
        aliases_yaml=PIPELINE / "aliases.yaml",
        holidays_yaml=PIPELINE / "holidays.yaml",
        meta=META,
    )


def query(path, sql):
    db = sqlite3.connect(path)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


@pytest.fixture
def db_path(tmp_path):
    out = tmp_path / "snapshot.sqlite"
    build(load_railview_json(FIXTURE), out)
    return out


def test_build_db_counts(db_path):
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    stop_count = sum(len(train["stops"]) for train in document["trains"])
    assert query(db_path, "SELECT COUNT(*) FROM trains") == [(6,)]
    assert query(db_path, "SELECT COUNT(*) FROM stop_times") == [(stop_count,)]
    assert query(db_path, "SELECT COUNT(*) FROM stations") == [(51,)]


def test_unknown_station_raises(tmp_path):
    train = load_railview_json(FIXTURE)[0]
    bad_train = replace(train, stops=[*train.stops, Stop("Atlantis", 500, 500)])
    with pytest.raises(UnknownStation, match="Atlantis"):
        build([bad_train], tmp_path / "bad.sqlite")


def test_alias_resolves_on_build(db_path):
    assert query(db_path, "SELECT dest_id FROM trains WHERE number = '90003'") == [("csmt",)]


def test_meta_written(db_path):
    assert dict(query(db_path, "SELECT key, value FROM meta")) == META


def test_overnight_minutes_preserved(db_path):
    rows = query(
        db_path,
        "SELECT dep_min FROM stop_times JOIN trains ON id = train_id"
        " WHERE number = '90006' AND station_id = 'kalyan'",
    )
    assert rows == [(1520,)]


def test_hhmm_text_is_read_as_minutes(tmp_path):
    document = json.loads(FIXTURE.read_text(encoding="utf-8"))
    document["trains"][0]["stops"][0][1:] = ["05:00", "05:01"]
    path = tmp_path / "hhmm.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    first_stop = load_railview_json(path)[0].stops[0]
    assert (first_stop.arr, first_stop.dep) == (300, 301)


def test_holidays_are_written(db_path):
    assert query(db_path, "SELECT name FROM holidays WHERE date = '2026-12-25'") == [("Christmas",)]
