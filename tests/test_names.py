import pytest

from mumbai_local_mcp.names import normalize


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Kalyan Jn", "kalyan"),
        ("Kalyan Junction", "kalyan"),
        ("Thane Station", "thane"),
        ("Kalyan Rly", "kalyan"),
        ("Vidya Vihar", "vidyavihar"),
        ("C.S.M.T.", "csmt"),
        ("  Thane  ", "thane"),
    ],
)
def test_normalize(name, expected):
    assert normalize(name) == expected
