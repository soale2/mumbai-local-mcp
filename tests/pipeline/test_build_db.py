import json
import sqlite3
from dataclasses import replace

import pytest
from conftest import FIXTURE_JSON, FIXTURE_META, build_fixture_db

from mumbai_local_mcp.names import normalize
from pipeline.build_db import PIPELINE_DIR, UnknownStation, build_db, main
from pipeline.model import Stop, load_railview_json, load_start_dates
from pipeline.vendor.railview_import import CANONICAL_STATIONS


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
    assert query(db_path, "SELECT COUNT(*) FROM stations") == [(107,)]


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
    main(["--json", str(FIXTURE_JSON), "--out", str(out), *extra])
    return out


def test_main_builds_the_file_with_meta_from_the_options(tmp_path):
    out = run_main(tmp_path, "--valid-until", "2027-06-28", "--source-pdfs", "up.pdf,dn.pdf")
    meta = dict(query(out, "SELECT key, value FROM meta"))
    assert (meta["timetable_valid_until"], meta["source_pdfs"]) == (
        "2027-06-28",
        "up.pdf,dn.pdf",
    )


def test_main_uses_the_json_name_and_no_end_date_by_default(tmp_path):
    meta = dict(query(run_main(tmp_path), "SELECT key, value FROM meta"))
    assert (meta["timetable_valid_until"], meta["source_pdfs"]) == ("", FIXTURE_JSON.name)


def test_main_writes_the_start_date_of_each_line_from_the_json(tmp_path):
    rows = query(run_main(tmp_path), "SELECT id, timetable_effective FROM lines")
    assert dict(rows) == {
        "central": "2024-10-05",
        "harbour": "2026-05-01",
        "trans_harbour": "2024-01-13",
        "western": "2026-09-01",
    }


def write_sources(tmp_path, *dates):
    sources = [{"railway": "CR", "line": "main", "valid_from": day} for day in dates]
    path = tmp_path / "sources.json"
    path.write_text(json.dumps({"sources": sources, "trains": []}), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "dates", [("2024-10-05", "2026-05-01"), ("2026-05-01", "2024-10-05")], ids=["first", "last"]
)
def test_line_with_two_pdf_dates_uses_the_older_date(tmp_path, dates):
    assert load_start_dates(write_sources(tmp_path, *dates)) == {"central": "2024-10-05"}


def build_from_lines_yaml(tmp_path, lines_text):
    lines = tmp_path / "lines.yaml"
    lines.write_text(lines_text, encoding="utf-8")
    aliases = tmp_path / "aliases.yaml"
    aliases.write_text("{}\n", encoding="utf-8")
    build_db(
        [],
        tmp_path / "out.sqlite",
        lines_yaml=lines,
        aliases_yaml=aliases,
        holidays_yaml=PIPELINE_DIR / "holidays.yaml",
        meta={},
    )


def path_of(db_path, line_id, branch):
    rows = query(
        db_path,
        f"SELECT station_id FROM line_paths WHERE line_id = '{line_id}' AND branch = '{branch}'"
        " ORDER BY seq",
    )
    return [station_id for (station_id,) in rows]


def test_line_paths_expand_branches(db_path):
    path = path_of(db_path, "central", "kasara")
    assert path[0] == "csmt"
    assert path[path.index("kalyan") + 1] == "shahad"


def test_line_path_of_a_branch_from_a_middle_station_stops_at_that_station(db_path):
    path = path_of(db_path, "trans_harbour", "panvel")
    assert path[path.index("turbhe") + 1] == "juinagar"


def test_shared_station_has_one_id(db_path):
    lines = query(db_path, "SELECT DISTINCT line_id FROM line_stations WHERE station_id = 'dadar'")
    assert sorted(lines) == [("central",), ("western",)]
    assert query(db_path, "SELECT COUNT(*) FROM stations WHERE id = 'dadar'") == [(1,)]


@pytest.mark.parametrize("station_id", ["goregaon", "mahim"])
def test_interchange_on_any_line_marks_the_station(db_path, station_id):
    rows = query(db_path, f"SELECT interchange FROM stations WHERE id = '{station_id}'")
    assert rows == [(1,)]


@pytest.mark.parametrize(
    ("spelling", "line_id"),
    [("WR", "western"), ("Harbour line", "harbour"), ("trans_harbour", "trans_harbour")],
)
def test_line_aliases(db_path, spelling, line_id):
    rows = query(
        db_path, f"SELECT line_id FROM line_aliases WHERE alias_norm = '{normalize(spelling)}'"
    )
    assert rows == [(line_id,)]


def test_every_importer_station_name_resolves(db_path):
    known = {alias for (alias,) in query(db_path, "SELECT alias_norm FROM station_aliases")}
    assert [name for name in CANONICAL_STATIONS if normalize(name) not in known] == []


@pytest.mark.parametrize(
    ("spelling", "station_id"),
    [
        ("Bombay Central", "mumbai_central"),
        ("Wadala", "wadala_road"),
        ("Guru Tegh Bahadur Nagar", "gtb_nagar"),
        ("CBD Belapur", "belapur_cbd"),
        ("Seawoods", "seawoods_darave_karave"),
        ("Vasai", "vasai_road"),
        ("Kings Circle", "kings_circle"),
    ],
)
def test_station_alias_resolves(db_path, spelling, station_id):
    rows = query(
        db_path,
        f"SELECT station_id FROM station_aliases WHERE alias_norm = '{normalize(spelling)}'",
    )
    assert rows == [(station_id,)]


def test_branch_from_unknown_station_raises(tmp_path):
    lines_text = """
lines:
  - id: test
    name: Test
    aliases: []
    interchanges: []
    branches:
      main: {stations: [Thane, Kalyan]}
      spur: {from: Atlantis, stations: [Kasara]}
"""
    with pytest.raises(UnknownStation, match="Atlantis"):
        build_from_lines_yaml(tmp_path, lines_text)


def test_line_alias_that_names_another_line_raises(tmp_path):
    lines_text = """
lines:
  - id: first
    name: First
    aliases: [Shared]
    interchanges: []
    branches:
      main: {stations: [Thane]}
  - id: second
    name: Second
    aliases: [Shared]
    interchanges: []
    branches:
      main: {stations: [Kalyan]}
"""
    with pytest.raises(ValueError, match="'Shared' for second"):
        build_from_lines_yaml(tmp_path, lines_text)


def write_one_train(tmp_path, railway, line):
    document = json.loads(FIXTURE_JSON.read_text(encoding="utf-8"))
    document["trains"] = document["trains"][:1]
    document["trains"][0].update(railway=railway, line=line)
    path = tmp_path / "one.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("railway", "line", "line_id"),
    [
        ("CR", "main", "central"),
        ("CR", "harbour", "harbour"),
        ("CR", "transharbour", "trans_harbour"),
        ("WR", "western", "western"),
    ],
)
def test_line_from_railway_and_line(tmp_path, railway, line, line_id):
    assert load_railview_json(write_one_train(tmp_path, railway, line))[0].line == line_id


def test_unknown_railway_and_line_raises(tmp_path):
    with pytest.raises(ValueError, match="unknown line 'western' of railway 'CR'"):
        load_railview_json(write_one_train(tmp_path, "CR", "western"))


def test_main_rejects_a_date_that_is_not_a_date(tmp_path):
    with pytest.raises(SystemExit):
        main(["--json", str(FIXTURE_JSON), "--out", str(tmp_path), "--valid-until", "2026-13-01"])
