import json
import sqlite3
from dataclasses import replace

import pytest
from conftest import FIXTURE_JSON, FIXTURE_META, build_fixture_db

from pipeline.build_db import PIPELINE_DIR, UnknownStation, build_db, main
from pipeline.model import Stop, load_railview_json


def query(path, sql):
    db = sqlite3.connect(path)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


@pytest.fixture
def db_path(tmp_path):
    return build_fixture_db(tmp_path / "snapshot.sqlite")


def test_build_db_writes_every_train(db_path):
    train_count = len(load_railview_json(FIXTURE_JSON))
    assert query(db_path, "SELECT COUNT(*) FROM trains") == [(train_count,)]


def test_build_db_writes_every_stop(db_path):
    document = json.loads(FIXTURE_JSON.read_text(encoding="utf-8"))
    stop_count = sum(len(train["stops"]) for train in document["trains"])
    assert query(db_path, "SELECT COUNT(*) FROM stop_times") == [(stop_count,)]


def test_build_db_writes_every_station(db_path):
    assert query(db_path, "SELECT COUNT(*) FROM stations") == [(51,)]


def test_unknown_station_raises(tmp_path):
    train = load_railview_json(FIXTURE_JSON)[0]
    bad_train = replace(train, stops=[*train.stops, Stop("Atlantis", 500, 500)])
    with pytest.raises(UnknownStation, match="Atlantis"):
        build_fixture_db(tmp_path / "bad.sqlite", [bad_train])


def test_alias_resolves_on_build(db_path):
    assert query(db_path, "SELECT dest_id FROM trains WHERE number = '90003'") == [("csmt",)]


def test_meta_written(db_path):
    assert dict(query(db_path, "SELECT key, value FROM meta")) == FIXTURE_META


def test_overnight_minutes_preserved(db_path):
    rows = query(
        db_path,
        "SELECT dep_min FROM stop_times JOIN trains ON id = train_id"
        " WHERE number = '90006' AND station_id = 'kalyan'",
    )
    assert rows == [(1520,)]


def test_hhmm_text_is_read_as_minutes(tmp_path):
    document = json.loads(FIXTURE_JSON.read_text(encoding="utf-8"))
    document["trains"][0]["stops"][0][1:] = ["05:00", "05:01"]
    path = tmp_path / "hhmm.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    first_stop = load_railview_json(path)[0].stops[0]
    assert (first_stop.arr, first_stop.dep) == (300, 301)


def test_holidays_are_written(db_path):
    assert query(db_path, "SELECT name FROM holidays WHERE date = '2026-12-25'") == [("Christmas",)]


def test_failed_build_keeps_the_old_file(db_path, tmp_path):
    before = db_path.read_bytes()
    train = load_railview_json(FIXTURE_JSON)[0]
    bad_train = replace(train, stops=[*train.stops, Stop("Atlantis", 500, 500)])
    with pytest.raises(UnknownStation):
        build_fixture_db(db_path, [bad_train])
    assert db_path.read_bytes() == before


def test_failed_build_leaves_no_temp_file(tmp_path):
    train = load_railview_json(FIXTURE_JSON)[0]
    bad_train = replace(train, stops=[*train.stops, Stop("Atlantis", 500, 500)])
    with pytest.raises(UnknownStation):
        build_fixture_db(tmp_path / "bad.sqlite", [bad_train])
    assert list(tmp_path.iterdir()) == []


def test_successful_build_leaves_no_temp_file(db_path):
    assert [path.name for path in db_path.parent.iterdir()] == ["snapshot.sqlite"]


def test_alias_that_names_another_station_raises_a_clear_error(tmp_path):
    aliases = tmp_path / "aliases.yaml"
    aliases.write_text("thane: [Kalyan]\n", encoding="utf-8")
    with pytest.raises(UnknownStation, match="alias 'Kalyan' for thane"):
        build_db(
            [],
            tmp_path / "out.sqlite",
            lines_yaml=PIPELINE_DIR / "lines.yaml",
            aliases_yaml=aliases,
            holidays_yaml=PIPELINE_DIR / "holidays.yaml",
            meta={},
        )


def test_alias_that_repeats_the_own_name_is_skipped(tmp_path):
    aliases = tmp_path / "aliases.yaml"
    aliases.write_text("kalyan: [Kalyan Jn]\n", encoding="utf-8")
    build_db(
        [],
        tmp_path / "out.sqlite",
        lines_yaml=PIPELINE_DIR / "lines.yaml",
        aliases_yaml=aliases,
        holidays_yaml=PIPELINE_DIR / "holidays.yaml",
        meta={},
    )
    assert (tmp_path / "out.sqlite").is_file()


def run_main(tmp_path, *extra):
    out = tmp_path / "cli.sqlite"
    main(["--json", str(FIXTURE_JSON), "--out", str(out), "--effective", "2026-06-29", *extra])
    return out


def test_main_builds_the_file_with_meta_from_the_options(tmp_path):
    out = run_main(tmp_path, "--valid-until", "2027-06-28", "--source-pdfs", "up.pdf,dn.pdf")
    meta = dict(query(out, "SELECT key, value FROM meta"))
    assert (meta["timetable_effective"], meta["timetable_valid_until"], meta["source_pdfs"]) == (
        "2026-06-29",
        "2027-06-28",
        "up.pdf,dn.pdf",
    )


def test_main_uses_the_json_name_and_no_end_date_by_default(tmp_path):
    meta = dict(query(run_main(tmp_path), "SELECT key, value FROM meta"))
    assert (meta["timetable_valid_until"], meta["source_pdfs"]) == ("", FIXTURE_JSON.name)


def test_main_rejects_a_date_that_is_not_a_date(tmp_path):
    with pytest.raises(SystemExit):
        main(["--json", str(FIXTURE_JSON), "--out", str(tmp_path), "--effective", "2026-13-01"])
