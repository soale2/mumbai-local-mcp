"""Check the mega block list and its effect on train answers."""

from datetime import date, datetime

import pytest
import yaml

from mumbai_local_mcp import blocks, db
from mumbai_local_mcp.trains import next_trains

MONDAY = date(2026, 12, 21)
EARLY = datetime(2026, 12, 21, 4, 0)
ENTRY = {
    "line": "Central",
    "from": "Matunga",
    "to": "Mulund",
    "direction": "down",
    "track": "fast",
    "effect": "diverted",
    "starts_at": "2026-12-21 5:00 am",
    "ends_at": "2026-12-21 6:00 am",
    "summary": "Down fast trains use the slow track.",
    "source": "https://example.com/notice",
}
LABEL = "Central line, Matunga to Mulund, Down, fast track, 21 December 5:00 am to 6:00 am"


@pytest.fixture
def placed(conn, tmp_path):
    """Return a function that reads one entry with changes and finds its place on the line."""

    def read(**changes):
        path = write(tmp_path, [{**ENTRY, **changes}])
        return blocks.place(conn, blocks.load_notices(path).blocks)

    return read


def write(tmp_path, entries, checked_dates=()):
    path = tmp_path / "mega_blocks.yaml"
    document = {"checked_dates": list(checked_dates), "blocks": entries}
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    return path


def search(conn, found, from_id="csmt", to_id="kalyan", **options):
    return next_trains(conn, from_id, to_id, when=EARLY, blocks=found, **options)


def marked(options):
    return {option.number for option in options if option.mega_block}


def test_train_in_the_block_is_marked_and_stays_in_the_answer(conn, placed):
    options, _ = search(conn, placed(), limit=3)
    assert [(o.number, o.mega_block) for o in options] == [
        ("90001", LABEL),
        ("90002", LABEL),
        ("90004", None),
    ]


def test_block_warning_comes_first_and_gives_the_notice(conn, placed):
    _, warnings = search(conn, placed(), limit=3)
    assert warnings[0] == (
        f"Mega block: {LABEL}. Down fast trains use the slow track."
        " Notice: https://example.com/notice"
    )


# Train 90001 leaves Matunga at 5:24 am and gets to Mulund at 5:51 am.
@pytest.mark.parametrize(
    ("starts_at", "ends_at", "is_marked"),
    [
        ("4:00 am", "5:24 am", False),
        ("4:00 am", "5:25 am", True),
        ("5:50 am", "6:00 am", True),
        ("5:51 am", "6:00 am", False),
    ],
)
def test_only_a_train_in_the_stretch_during_the_block_is_marked(
    conn, placed, starts_at, ends_at, is_marked
):
    found = placed(starts_at=f"2026-12-21 {starts_at}", ends_at=f"2026-12-21 {ends_at}")
    options, _ = search(conn, found)
    assert ("90001" in marked(options)) is is_marked


def test_block_on_another_day_has_no_effect(conn, placed):
    found = placed(starts_at="2026-12-20 5:00 am", ends_at="2026-12-20 6:00 am")
    options, warnings = search(conn, found)
    assert (marked(options), warnings) == (set(), [])


@pytest.mark.parametrize(
    ("direction", "is_marked"), [("up", True), ("both", True), ("down", False)]
)
def test_direction_of_the_block(conn, placed, direction, is_marked):
    found = placed(direction=direction, ends_at="2026-12-21 11:59 pm")
    options, _ = search(conn, found, "kalyan", "csmt", limit=1)
    assert bool(marked(options)) is is_marked


def test_order_of_the_stations_in_the_entry_does_not_matter(conn, placed):
    options, _ = search(conn, placed(**{"from": "Mulund", "to": "Matunga"}))
    assert "90001" in marked(options)


def test_block_after_the_station_where_the_rider_gets_off_has_no_effect(conn, placed):
    options, _ = search(conn, placed(), "csmt", "dadar")
    assert marked(options) == set()


def test_block_before_the_station_where_the_rider_gets_on_marks_the_train(conn, placed):
    options, _ = search(conn, placed(effect="suspended"), "thane", "dombivli")
    assert "90001" in marked(options)


def test_suspended_service_removes_the_train_and_says_so(conn, placed):
    options, warnings = search(conn, placed(effect="suspended"), limit=1)
    assert [option.number for option in options] == ["90004"]
    assert warnings[0].startswith(f"Mega block: {LABEL}.")
    assert warnings[1] == (
        "2 trains are not in this answer because a mega block stops or cancels them."
    )


def test_cancelled_train_is_removed_also_outside_the_block_hours(conn, placed):
    options, warnings = search(conn, placed(cancelled_trains=["90004"]))
    monday = [o.number for o in options if o.service_date == "2026-12-21"]
    tuesday = [o.number for o in options if o.service_date == "2026-12-22"]
    assert "90004" not in monday
    assert "90001" in tuesday
    assert "1 train is not in this answer because a mega block stops or cancels it." in warnings


def test_cancelled_train_runs_again_on_the_next_day(conn, placed):
    options, _ = search(conn, placed(cancelled_trains=["90004"]), limit=20)
    days = [o.service_date for o in options if o.number == "90004"]
    assert days == ["2026-12-22"]


def test_block_after_midnight_marks_a_train_of_the_service_day_before(conn, placed):
    found = placed(
        **{"from": "Thane", "to": "Kalyan"},
        starts_at="2026-12-22 12:30 am",
        ends_at="2026-12-22 4:30 am",
    )
    options, _ = search(conn, found, limit=20)
    assert [(o.number, o.service_date) for o in options if o.mega_block] == [
        ("90006", "2026-12-21")
    ]


def test_checked_dates_are_dates(tmp_path):
    notices = blocks.load_notices(write(tmp_path, [], ["2026-12-21"]))
    assert notices.checked_dates == {MONDAY}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"direction": "left"}, "direction"),
        ({"track": "middle"}, "track"),
        ({"effect": "bad"}, "effect"),
        ({"starts_at": "2026-12-21 17:00"}, "starts_at"),
        ({"ends_at": "2026-12-21 4:00 am"}, "ends_at"),
        ({"source": "a friend"}, "source"),
        ({"summary": ""}, "summary"),
        ({"spelling": "x"}, "spelling"),
        ({"cancelled_trains": [90004]}, "cancelled_trains"),
    ],
)
def test_bad_entry_names_the_field(tmp_path, changes, message):
    with pytest.raises(ValueError, match=message):
        blocks.load_notices(write(tmp_path, [{**ENTRY, **changes}]))


def test_missing_field_is_an_error(tmp_path):
    entry = {key: value for key, value in ENTRY.items() if key != "line"}
    with pytest.raises(ValueError, match="line"):
        blocks.load_notices(write(tmp_path, [entry]))


@pytest.mark.parametrize("to", ["Bandra", "Matunga"], ids=["other_line", "same_station"])
def test_stretch_that_is_not_on_the_line_is_an_error(placed, to):
    with pytest.raises(ValueError, match=to):
        placed(to=to)


def test_unknown_cancelled_train_is_an_error(placed):
    with pytest.raises(ValueError, match="12345"):
        placed(cancelled_trains=["12345"])


def test_blocks_on_a_date_include_a_block_that_continues_after_midnight(conn, placed):
    night = placed(starts_at="2026-12-20 11:30 pm", ends_at="2026-12-21 4:30 am")
    days = [date(2026, 12, 19), date(2026, 12, 20), MONDAY, date(2026, 12, 22)]
    assert [bool(blocks.on_date(night, day)) for day in days] == [False, True, True, False]


def test_list_in_the_package_is_correct(monkeypatch):
    monkeypatch.delenv(db.DB_ENV_VAR, raising=False)
    conn = db.open_db()
    notices = blocks.load_notices()
    assert len(blocks.place(conn, notices.blocks)) == len(notices.blocks)
    conn.close()
