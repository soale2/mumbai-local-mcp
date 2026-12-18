import pytest

from mumbai_local_mcp.stations import (
    AmbiguousStation,
    LineBranch,
    StationNotFound,
    find,
    resolve,
)


@pytest.mark.parametrize(
    ("query", "station_id"),
    [
        ("VT", "csmt"),
        ("cst", "csmt"),
        (" CSMT ", "csmt"),
        ("Victoria Terminus", "csmt"),
        ("Thana", "thane"),
        ("dombivali", "dombivli"),
        ("Kalyan Jn", "kalyan"),
        ("Ghatkoper", "ghatkopar"),
    ],
)
def test_find_station_variants(conn, query, station_id):
    assert resolve(conn, query).id == station_id


def test_find_exact_alias_returns_one_result_with_full_score(conn):
    matches = find(conn, "VT")
    assert [(m.id, m.score) for m in matches] == [("csmt", 1.0)]


def test_find_returns_line_and_branch_of_station(conn):
    assert find(conn, "Kalyan")[0].lines == [LineBranch("Central", "main")]


def test_find_respects_limit(conn):
    assert len(find(conn, "road", limit=2)) == 2


def test_find_station_ambiguous(conn):
    with pytest.raises(AmbiguousStation) as error:
        resolve(conn, "road")
    assert len(error.value.candidates) >= 2


def test_find_station_lists_all_lines(conn):
    assert resolve(conn, "Vashi").lines == [
        LineBranch("Harbour", "main"),
        LineBranch("Trans-Harbour", "main"),
    ]


def test_find_station_not_found(conn):
    with pytest.raises(StationNotFound) as error:
        resolve(conn, "Hogwarts")
    assert error.value.query == "Hogwarts"


def test_find_station_not_found_suggests_close_stations(conn):
    with pytest.raises(StationNotFound) as error:
        resolve(conn, "Hogwarts")
    assert 0 < len(error.value.suggestions) <= 3


def test_find_station_not_found_without_letters_suggests_nothing(conn):
    with pytest.raises(StationNotFound) as error:
        resolve(conn, "--")
    assert error.value.suggestions == []
