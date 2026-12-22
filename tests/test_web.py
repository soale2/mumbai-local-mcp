"""Check the hosted server over HTTP."""

import pytest
from starlette.testclient import TestClient

from mumbai_local_mcp import web
from mumbai_local_mcp.db import DB_ENV_VAR

HOST = "mumbai-local.example.com"
MCP_HEADERS = {"accept": "application/json, text/event-stream", "host": HOST}


@pytest.fixture(autouse=True)
def fixture_db(monkeypatch, fixture_db_path):
    monkeypatch.setenv(DB_ENV_VAR, str(fixture_db_path))


@pytest.fixture
def client():
    with TestClient(web.create_app([HOST]), base_url=f"https://{HOST}") as test_client:
        yield test_client


def rpc(client, method, params=None, *, ip="203.0.113.5", host=HOST):
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
    headers = {**MCP_HEADERS, "host": host, "x-forwarded-for": f"{ip}, 10.0.0.1"}
    return client.post("/mcp", json=body, headers=headers)


INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "test", "version": "1"},
}


def test_health_is_ok(client):
    response = client.get("/health", headers={"host": HOST})
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "data_as_of": "2026-12-15"}


def test_health_answers_a_head_request(client):
    assert client.head("/health", headers={"host": HOST}).status_code == 200


def test_initialize_over_http(client):
    response = rpc(client, "initialize", INITIALIZE)
    assert response.status_code == 200
    assert response.json()["result"]["serverInfo"]["name"] == "mumbai-local"


def test_tool_call_over_http_without_a_session(client):
    arguments = {
        "from_station": "CSMT",
        "to_station": "Kalyan",
        "after_time": "6 pm",
        "date": "2026-12-21",
        "limit": 1,
    }
    response = rpc(client, "tools/call", {"name": "next_trains", "arguments": arguments})
    assert response.status_code == 200
    assert '"number": "90006"' in response.json()["result"]["content"][0]["text"]


def test_unknown_host_is_refused(client):
    assert rpc(client, "initialize", INITIALIZE, host="evil.example.com").status_code == 421


def test_too_many_requests_from_one_address_are_refused(monkeypatch, client):
    monkeypatch.setattr(web, "REQUESTS_PER_MINUTE", 3)
    codes = [rpc(client, "initialize", INITIALIZE).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert rpc(client, "initialize", INITIALIZE, ip="198.51.100.7").status_code == 200


def test_health_has_no_rate_limit(monkeypatch, client):
    monkeypatch.setattr(web, "REQUESTS_PER_MINUTE", 1)
    codes = {client.get("/health", headers={"host": HOST}).status_code for _ in range(3)}
    assert codes == {200}


def test_rate_limit_resets_after_a_minute(monkeypatch, client):
    monkeypatch.setattr(web, "REQUESTS_PER_MINUTE", 1)
    now = [1000.0]
    monkeypatch.setattr(web, "_clock", lambda: now[0])
    assert rpc(client, "initialize", INITIALIZE).status_code == 200
    assert rpc(client, "initialize", INITIALIZE).status_code == 429
    now[0] += 61
    assert rpc(client, "initialize", INITIALIZE).status_code == 200


@pytest.mark.parametrize(
    ("environment", "expected"),
    [
        ({}, []),
        ({"RENDER_EXTERNAL_HOSTNAME": "a.onrender.com"}, ["a.onrender.com"]),
        (
            {"MUMBAI_LOCAL_ALLOWED_HOSTS": "a.example.com, b.example.com"},
            ["a.example.com", "b.example.com"],
        ),
    ],
)
def test_allowed_hosts_come_from_the_environment(environment, expected):
    assert web.allowed_hosts(environment) == expected
