import asyncio

import pytest

from mumbai_local_mcp import server
from mumbai_local_mcp.db import DB_ENV_VAR

ENVELOPE_KEYS = {"data_as_of", "timetable_effective", "notice", "warnings"}


@pytest.fixture(autouse=True)
def fixture_db(monkeypatch, fixture_db_path):
    monkeypatch.setenv(DB_ENV_VAR, str(fixture_db_path))


def test_server_lists_both_tools():
    tools = asyncio.run(server.mcp.list_tools())
    assert {tool.name for tool in tools} == {"find_station", "next_trains"}


@pytest.mark.parametrize(
    "call",
    [
        lambda: server.find_station("Thane"),
        lambda: server.next_trains("CSMT", "Kalyan", "18:00", "2026-12-21"),
        lambda: server.next_trains("CSMT", "CSMT"),
    ],
    ids=["find_station", "next_trains", "error"],
)
def test_envelope_fields(call):
    response = call()
    assert response.keys() >= ENVELOPE_KEYS
    assert response["data_as_of"] == "2026-12-15"
    assert response["timetable_effective"] == "2026-06-29"
    assert response["notice"] == "Times are scheduled, not live."
    assert isinstance(response["warnings"], list)


def test_find_station_returns_matches():
    response = server.find_station("thane")
    assert [match["name"] for match in response["matches"]] == ["Thane"]


def test_same_station_is_an_error_message():
    response = server.next_trains("CSMT", "CSMT")
    assert response["error"] == "From and to are the same station."
    assert response["suggestions"] == []


def test_unknown_station_is_an_error_message_with_suggestions():
    response = server.next_trains("Andheri", "CSMT")
    assert "Andheri" in response["error"]
    assert response["suggestions"]
    assert all(isinstance(name, str) for name in response["suggestions"])


def test_unreadable_time_is_the_parse_message():
    response = server.next_trains("Thane", "CSMT", after_time="soon")
    assert response["error"] == "Couldn't read time 'soon'. Use e.g. 18:05 or 6:05 pm."


def test_unreadable_date_is_an_error_message():
    response = server.next_trains("Thane", "CSMT", after_time="18:00", date="21/12/2026")
    assert response["error"] == "Couldn't read date '21/12/2026'. Use YYYY-MM-DD, e.g. 2026-12-21."


def test_next_trains_tool_happy_path():
    response = server.next_trains("CSMT", "Kalyan", after_time="6 pm", date="2026-12-21")
    assert (response["from"], response["to"]) == ("CSMT", "Kalyan")
    first = response["trains"][0]
    assert (first["number"], first["departs"], first["service_date"]) == (
        "90006",
        "23:50",
        "2026-12-21",
    )


@pytest.mark.parametrize(("limit", "expected"), [(0, 1), (2, 2)])
def test_next_trains_limit_is_clamped(limit, expected):
    response = server.next_trains("CSMT", "Kalyan", "18:00", "2026-12-21", limit=limit)
    assert len(response["trains"]) == expected
