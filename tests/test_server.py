import asyncio
import sqlite3
from contextlib import closing

import pytest

from mumbai_local_mcp import blocks, server
from mumbai_local_mcp.db import DB_ENV_VAR

ENVELOPE_KEYS = {"data_as_of", "timetable_effective", "notice", "warnings"}


@pytest.fixture(autouse=True)
def fixture_db(monkeypatch, fixture_db_path):
    monkeypatch.setenv(DB_ENV_VAR, str(fixture_db_path))


def test_server_lists_all_tools():
    tools = asyncio.run(server.mcp.list_tools())
    assert {tool.name for tool in tools} == {
        "find_station",
        "next_trains",
        "route",
        "line_info",
        "mega_blocks",
    }


@pytest.mark.parametrize(
    "call",
    [
        lambda: server.find_station("Thane"),
        lambda: server.next_trains("CSMT", "Kalyan", "18:00", "2026-12-21"),
        lambda: server.route("Churchgate", "Thane"),
        lambda: server.line_info("Harbour"),
        lambda: server.next_trains("CSMT", "CSMT"),
    ],
    ids=["find_station", "next_trains", "route", "line_info", "error"],
)
def test_envelope_fields(call):
    response = call()
    assert response.keys() >= ENVELOPE_KEYS
    assert response["data_as_of"] == "2026-12-15"
    assert response["notice"] == "Times are scheduled, not live."
    assert isinstance(response["warnings"], list)


ALL_START_DATES = {
    "Central": "2024-10-05",
    "Trans-Harbour": "2024-01-13",
    "Harbour": "2026-05-01",
    "Western": "2026-09-01",
}


@pytest.mark.parametrize(
    ("call", "line_names"),
    [
        (lambda: server.next_trains("CSMT", "Kalyan", "18:00", "2026-12-21"), ["Central"]),
        (lambda: server.route("Churchgate", "Thane"), ["Western", "Central"]),
        (lambda: server.line_info("Harbour"), ["Harbour"]),
    ],
    ids=["next_trains", "route", "line_info"],
)
def test_answer_gives_the_start_date_of_each_line_in_it(call, line_names):
    expected = {name: ALL_START_DATES[name] for name in line_names}
    assert call()["timetable_effective"] == expected


@pytest.mark.parametrize(
    "call",
    [
        lambda: server.find_station("Thane"),
        lambda: server.next_trains("CSMT", "CSMT"),
        lambda: server.next_trains("Churchgate", "Thane", "18:00", "2026-12-21"),
    ],
    ids=["find_station", "error", "no_trains"],
)
def test_answer_without_a_line_gives_the_start_date_of_all_lines(call):
    assert call()["timetable_effective"] == ALL_START_DATES


def test_find_station_returns_matches():
    response = server.find_station("thane")
    assert [match["name"] for match in response["matches"]] == ["Thane"]


def test_find_station_names_the_line_of_each_branch():
    match = server.find_station("Vashi")["matches"][0]
    assert match["lines"] == [
        {"line": "Harbour", "branch": "main"},
        {"line": "Trans-Harbour", "branch": "main"},
    ]


def test_same_station_is_an_error_message():
    response = server.next_trains("CSMT", "CSMT")
    assert response["error"] == "From and to are the same station."
    assert response["suggestions"] == []


def test_unknown_station_is_an_error_message_with_suggestions():
    response = server.next_trains("Hogwarts", "CSMT")
    assert "Hogwarts" in response["error"]
    assert response["suggestions"]
    assert all(isinstance(name, str) for name in response["suggestions"])


def test_unreadable_time_is_the_parse_message():
    response = server.next_trains("Thane", "CSMT", after_time="soon")
    assert response["error"] == "Couldn't read time 'soon'. Use a time such as 6:05 pm."


def test_unreadable_date_is_an_error_message():
    response = server.next_trains("Thane", "CSMT", after_time="18:00", date="21/12/2026")
    assert response["error"] == "Couldn't read date '21/12/2026'. Use YYYY-MM-DD, e.g. 2026-12-21."


def test_next_trains_tool_happy_path():
    response = server.next_trains("CSMT", "Kalyan", after_time="6 pm", date="2026-12-21")
    assert (response["from"], response["to"]) == ("CSMT", "Kalyan")
    first = response["trains"][0]
    assert (first["number"], first["departs"], first["service_date"]) == (
        "90006",
        "11:50 pm",
        "2026-12-21",
    )


@pytest.mark.parametrize(("limit", "expected"), [(0, 1), (2, 2)])
def test_next_trains_limit_is_clamped(limit, expected):
    response = server.next_trains("CSMT", "Kalyan", "18:00", "2026-12-21", limit=limit)
    assert len(response["trains"]) == expected


def test_route_tool_happy_path():
    response = server.route("churchgate", "thana")
    assert (response["from"], response["to"]) == ("Churchgate", "Thane")
    assert response["changes"] == ["Dadar"]
    assert response["total_stops"] == 19
    assert response["legs"] == [
        {
            "line": "Western",
            "branch": "main",
            "board": "Churchgate",
            "alight": "Dadar",
            "stops": 8,
        },
        {"line": "Central", "branch": "main", "board": "Dadar", "alight": "Thane", "stops": 11},
    ]


def test_route_tool_without_a_direct_train_has_no_warning():
    assert server.route("Churchgate", "Thane")["warnings"] == []


def test_route_tool_warns_when_some_trains_go_direct():
    response = server.route("Goregaon", "Panvel")
    assert response["changes"] == ["Wadala Road"]
    assert response["warnings"] == [
        "Some trains go direct from Goregaon to Panvel. Use next_trains to get the times."
    ]


def test_route_tool_without_a_change_has_no_direct_train_warning():
    assert server.route("CSMT", "Thane")["warnings"] == []


@pytest.mark.parametrize(
    "call",
    [
        lambda: server.route("Kharkopar", "CSMT"),
        lambda: server.route("CSMT", "Kharkopar"),
        lambda: server.next_trains("CSMT", "Kharkopar", "4 am", "2026-12-21"),
    ],
    ids=["route_from", "route_to", "next_trains"],
)
def test_warning_when_a_station_name_is_not_an_exact_match(call):
    assert call()["warnings"] == ["'Kharkopar' was read as Kopar."]


@pytest.mark.parametrize(
    ("from_station", "to_station", "message", "has_suggestions"),
    [
        ("VT", "CSMT", "From and to are the same station.", False),
        ("Hogwarts", "CSMT", "No station matches 'Hogwarts'.", True),
        ("CSMT", "Hogwarts", "No station matches 'Hogwarts'.", True),
        ("CSMT", "road", "More than one station matches 'road'.", True),
        ("", "CSMT", "No station matches ''.", False),
    ],
    ids=["same", "unknown_from", "unknown_to", "ambiguous", "empty"],
)
def test_route_tool_errors_are_messages(from_station, to_station, message, has_suggestions):
    response = server.route(from_station, to_station)
    assert response["error"] == message
    assert bool(response["suggestions"]) is has_suggestions


def test_route_tool_without_a_path_is_an_error_message(monkeypatch, fixture_db_path, tmp_path):
    path = tmp_path / "island.sqlite"
    path.write_bytes(fixture_db_path.read_bytes())
    with closing(sqlite3.connect(path)) as writable:
        writable.execute("INSERT INTO stations (id, name) VALUES ('atlantis', 'Atlantis')")
        writable.execute("INSERT INTO station_aliases VALUES ('atlantis', 'atlantis')")
        writable.commit()
    monkeypatch.setenv(DB_ENV_VAR, str(path))
    response = server.route("CSMT", "Atlantis")
    assert response["error"] == "No route connects CSMT and Atlantis."
    assert response["suggestions"] == []


def test_line_info_tool():
    line = server.line_info("harbour line")["line"]
    assert (line["id"], line["name"]) == ("harbour", "Harbour")
    assert [(b["name"], b["starts_at"]) for b in line["branches"]] == [
        ("main", None),
        ("goregaon", "Wadala Road"),
    ]
    assert line["branches"][0]["stations"][0] == {
        "name": "CSMT",
        "interchange": True,
        "other_lines": ["Central"],
    }


def test_line_info_tool_unknown_line_is_an_error_message_with_line_names():
    response = server.line_info("blue line")
    assert response["error"] == "No line matches 'blue line'."
    assert set(response["suggestions"]) == {"Central", "Harbour", "Trans-Harbour", "Western"}


@pytest.fixture
def block_list(monkeypatch, tmp_path):
    """Return a function that gives the server a list with one block on 2026-12-21."""

    def use(checked_dates):
        path = tmp_path / "mega_blocks.yaml"
        path.write_text(
            f"checked_dates: {checked_dates}\n"
            "blocks:\n"
            "  - line: Central\n"
            "    from: Matunga\n"
            "    to: Mulund\n"
            "    direction: down\n"
            "    track: fast\n"
            "    effect: diverted\n"
            "    starts_at: 2026-12-21 5:00 am\n"
            "    ends_at: 2026-12-21 6:00 am\n"
            "    summary: Down fast trains use the slow track.\n"
            "    source: https://example.com/notice\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(blocks, "DEFAULT_PATH", path)

    return use


def test_next_trains_tool_marks_a_train_in_a_mega_block(block_list):
    block_list("[2026-12-21]")
    response = server.next_trains("CSMT", "Kalyan", "4 am", "2026-12-21", limit=1)
    assert response["mega_blocks_checked"] is True
    assert response["trains"][0]["mega_block"].startswith("Central line, Matunga to Mulund")
    assert response["warnings"][0].startswith("Mega block: Central line")


@pytest.mark.parametrize(
    ("day", "warns"), [("2026-12-21", False), ("2026-12-26", True), ("2026-12-27", True)]
)
def test_unchecked_weekend_has_a_warning(block_list, day, warns):
    block_list("[]")
    response = server.next_trains("CSMT", "Kalyan", "7 pm", day, limit=1)
    text = "Nobody checked the mega block notices for this date."
    assert response["mega_blocks_checked"] is False
    assert any(text in warning for warning in response["warnings"]) is warns


def test_checked_is_false_when_a_train_in_the_answer_is_on_an_unchecked_date(block_list):
    block_list("[2026-12-21]")
    response = server.next_trains("CSMT", "Kalyan", "7 pm", "2026-12-21", limit=3)
    assert response["mega_blocks_checked"] is False


def test_mega_blocks_tool_lists_the_blocks_of_a_date(block_list):
    block_list("[2026-12-21]")
    response = server.mega_blocks(date="2026-12-21")
    assert (response["date"], response["checked"]) == ("2026-12-21", True)
    assert response["blocks"] == [
        {
            "line": "Central",
            "from": "Matunga",
            "to": "Mulund",
            "direction": "down",
            "track": "fast",
            "effect": "diverted",
            "starts": "21 December 5:00 am",
            "ends": "21 December 6:00 am",
            "cancelled_trains": [],
            "summary": "Down fast trains use the slow track.",
            "source": "https://example.com/notice",
        }
    ]
    assert response["warnings"] == []


@pytest.mark.parametrize(("line", "count"), [("main line", 1), ("WR", 0)])
def test_mega_blocks_tool_line_filter(block_list, line, count):
    block_list("[2026-12-21]")
    assert len(server.mega_blocks(line, "2026-12-21")["blocks"]) == count


def test_mega_blocks_tool_does_not_say_all_is_clear_for_an_unchecked_date(block_list):
    block_list("[]")
    response = server.mega_blocks(date="2026-12-24")
    assert (response["checked"], response["blocks"]) == (False, [])
    assert "Nobody checked the mega block notices" in response["warnings"][0]


@pytest.mark.parametrize("arguments", [("blue line", None), (None, "tomorrow")])
def test_mega_blocks_tool_errors_are_messages(block_list, arguments):
    block_list("[]")
    assert server.mega_blocks(*arguments)["error"]


def test_main_runs_http_on_the_port_from_the_environment(monkeypatch):
    calls = []
    monkeypatch.setattr("uvicorn.run", lambda app, **options: calls.append(options))
    monkeypatch.setenv("PORT", "10000")
    server.main(["--transport", "http", "--host", "0.0.0.0"])
    assert calls == [{"host": "0.0.0.0", "port": 10000}]
