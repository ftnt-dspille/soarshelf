"""mockpack: sanitizer leak gate, WireMock stub format, coverage, auth profiles, replay and the HTTP server."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
import requests

from mockpack.auth import decode_claims, make_jwt
from mockpack.replay import check_case, load_pack_dir, make_server
from mockpack.sanitize import LeakError, Sanitizer, assert_clean
from mockpack.stubs import coverage, load_pack, validate_stub, write_case

REPO = Path(__file__).resolve().parents[2]
GRAPH = REPO / "content/connectors/call-any-microsoft-graph-endpoint-paging-batch-and-five-sign/package/microsoft-graph-generic-v2"
O365 = REPO / "content/connectors/pull-office-365-endpoint-ips-and-urls-as-indicators/package/microsoft-office-365-feed-v2"
needs_content = pytest.mark.skipif(not GRAPH.exists(), reason="connector content not checked out")

FAKE_TOKEN = "eyJhbGciOiJSUzI1NiJ9.eyJhdWQiOiJ4In0.c2lnbmF0dXJl"
SECRET = "s3cret-value-xyz"


def _case(op="ping", case="ok-normal", kind="success", **extra):
    ex = {"auth": False,
          "request": {"method": "GET", "host": "api.example.com", "path": "/v1/ping",
                      "query": {"ClientRequestId": "abc"}, "headers": {"Accept": "application/json"}, "body": None},
          "response": {"status": 200, "headers": {"Content-Type": "application/json"},
                       "body": {"ok": True, "items": [{"id": 1}]}, "body_encoding": "json"}}
    mock = {"connector": "demo", "operation": op, "case": case, "variant": "normal", "kind": kind,
            "provenance": "recorded", "data_class": "public", "source": {"vendor": "demo"}, "note": "",
            "config": {}, "params": {}, "exchanges": [ex], "result": {"ok": True}, "error": None}
    mock.update(extra)
    return mock


def test_sanitizer_removes_tokens_secrets_and_tenant_ids():
    s = Sanitizer()
    dirty = (f"Authorization: Bearer {FAKE_TOKEN}\n"
             "client_secret=" + SECRET + "\n"
             "tenant 11111111-2222-4333-8444-555555555555 user someone@fixture.example.test "
             "host fixture-tenant.onmicrosoft.com")
    clean = s.text(dirty)
    assert FAKE_TOKEN not in clean
    assert SECRET not in clean
    assert "11111111-2222-4333-8444-555555555555" not in clean
    assert "fixture-tenant.onmicrosoft.com" not in clean
    assert "someone@fixture.example.test" not in clean


def test_sanitizer_is_deterministic_and_keeps_public_guids():
    s = Sanitizer()
    a = s.text("id 11111111-2222-4333-8444-555555555555")
    assert a == Sanitizer().text("id 11111111-2222-4333-8444-555555555555")
    keep = "00000003-0000-0000-c000-000000000000"
    assert keep in Sanitizer().text(f"app {keep}")


def test_assert_clean_refuses_a_forbidden_value():
    with pytest.raises(LeakError):
        assert_clean(f"left in: {SECRET}", [SECRET])
    assert_clean("nothing here", [SECRET])


def test_write_load_round_trip_keeps_exchanges(tmp_path):
    top = tmp_path / "demo"
    top.mkdir()
    (top / "info.json").write_text(json.dumps({"operations": [{"operation": "ping"}]}))
    write_case(top, _case(), [])
    meta, cases, problems = load_pack(top)
    assert problems == []
    got = cases[("ping", "ok-normal")]
    assert got["kind"] == "success"
    assert got["exchanges"][0]["response"]["body"] == {"ok": True, "items": [{"id": 1}]}
    assert got["exchanges"][0]["request"]["path"] == "/v1/ping"


def test_stub_file_name_must_match_metadata(tmp_path):
    stub = {"request": {"method": "GET", "urlPath": "/x"}, "response": {"status": 200},
            "scenarioName": "a/b", "newScenarioState": "step-1",
            "metadata": {"mockpack": {"operation": "ping", "case": "ok-normal", "step": 1, "kind": "success",
                                      "provenance": "recorded", "case_meta": {}}}}
    assert validate_stub(stub, "mappings/ping--ok-normal--01.json") == []
    assert validate_stub(stub, "mappings/other.json")


def test_coverage_counts_success_and_error_classes(tmp_path):
    top = tmp_path / "demo"
    top.mkdir()
    (top / "info.json").write_text(json.dumps({"operations": [{"operation": "ping"}, {"operation": "add"}]}))
    write_case(top, _case(), [])
    err = _case(case="err-404", kind="error")
    err["exchanges"][0]["response"] = {"status": 404, "headers": {}, "body": {"error": "gone"}, "body_encoding": "json"}
    err["result"] = None
    err["error"] = {"type": "ConnectorError"}
    write_case(top, err, [])
    cov = coverage(top)
    assert cov["ops"] == 2
    assert cov["success"] == 1 and cov["error"] == 1
    assert cov["missing_success"] == ["add"]
    assert cov["per_op"]["ping"]["error"] == "recorded"


@needs_content
def test_graph_pack_loads_and_every_case_replays_cleanly():
    pack = load_pack_dir(GRAPH)
    assert pack.problems == []
    assert pack.cases
    for (op, case), mock in sorted(pack.cases.items()):
        assert check_case(GRAPH, mock, pack) == [], f"{op}/{case}"


@needs_content
def test_o365_pack_loads_and_every_case_replays_cleanly():
    pack = load_pack_dir(O365)
    assert pack.problems == []
    for (op, case), mock in sorted(pack.cases.items()):
        assert check_case(O365, mock, pack) == [], f"{op}/{case}"


def test_jwt_round_trip_carries_claims():
    token = make_jwt({"roles": ["Mail.Read"], "tid": "t"})
    assert token.count(".") == 2
    assert decode_claims(token)["roles"] == ["Mail.Read"]


@needs_content
def test_http_server_serves_token_and_permission_403(tmp_path):
    top = tmp_path / "graphpack"
    (top / "tests/mockpack").mkdir(parents=True)
    (top / "tests/mockpack/pack.json").write_text(json.dumps({
        "pack": "graphpack", "auth": {"profile": "oauth2", "options": {"roles": ["User.Read"]}},
        "mounts": [], "permissions": [{"method": "GET", "path_prefix": "/v1.0/reports/", "required": "Reports.Read.All"}]}))
    (top / "info.json").write_text(json.dumps({"operations": [{"operation": "ping"}]}))
    server = make_server([top], port=0)
    host, port = server.server_address
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://{host}:{port}/graphpack"
        tok = requests.post(f"{base}/11111111-2222-4333-8444-555555555555/oauth2/v2.0/token",
                            data={"grant_type": "client_credentials", "client_id": "c", "client_secret": "x"},
                            timeout=5)
        assert tok.status_code == 200
        claims = decode_claims(tok.json()["access_token"])
        assert claims["roles"] == ["User.Read"]
        bad = requests.post(f"{base}/t/oauth2/v2.0/token",
                            data={"grant_type": "client_credentials", "client_secret": "MOCK-BAD-SECRET"}, timeout=5)
        assert bad.status_code == 401 and bad.json()["error"] == "invalid_client"
        denied = requests.get(f"{base}/v1.0/reports/x", headers={"Authorization": f"Bearer {tok.json()['access_token']}"},
                              timeout=5)
        assert denied.status_code == 403
        assert "Reports.Read.All" in denied.json()["error"]["message"]
        bare = requests.post(f"http://{host}:{port}/t/oauth2/v2.0/token",
                             data={"grant_type": "client_credentials", "client_id": "c"}, timeout=5)
        assert bare.status_code == 200, "a single served pack answers without its name in the path"
    finally:
        server.shutdown()
        server.server_close()


def test_har_import_sanitizes_tokens_and_tenant_ids():
    from mockpack.har import entries_to_exchanges
    har = {"log": {"version": "1.2", "entries": [{
        "request": {"method": "POST", "url": "https://login.microsoftonline.com/11111111-2222-4333-8444-555555555555/oauth2/v2.0/token?ClientRequestId=abc",
                    "headers": [{"name": "Authorization", "value": f"Bearer {FAKE_TOKEN}"}],
                    "postData": {"mimeType": "application/x-www-form-urlencoded",
                                 "text": "client_secret=" + SECRET + "&client_id=c"}},
        "response": {"status": 200, "headers": [{"name": "Content-Type", "value": "application/json"}],
                     "content": {"text": json.dumps({"access_token": FAKE_TOKEN, "tenant": "fixture-tenant.onmicrosoft.com",
                                                     "mail": "someone@fixture.example.test"})}}}]}}
    exchanges = entries_to_exchanges(har, Sanitizer())
    blob = json.dumps(exchanges)
    for leak in (FAKE_TOKEN, SECRET, "11111111-2222-4333-8444-555555555555", "fixture-tenant.onmicrosoft.com",
                 "someone@fixture.example.test"):
        assert leak not in blob, leak
    assert "Authorization" not in blob and "authorization" not in blob


@needs_content
def test_committed_packs_hold_no_live_tenant_values():
    """Regression guard: when the local Microsoft env file exists, none of its identifiers may be in a pack.
    Values are never printed; the test only reports which file failed."""
    env_file = Path.home() / "PycharmProjects/Miscellaneous/fortisoar/scratch/.env.m365"
    if not env_file.exists():
        pytest.skip("local Microsoft env file not present")
    from mockpack.record import load_env_file
    values = [v for k, v in load_env_file(env_file).items()
              if k in ("M365_TENANT_ID", "M365_CLIENT_ID") and len(v) >= 6]
    for top in (GRAPH, O365):
        for f in sorted((top / "tests/mockpack").rglob("*.json")):
            text = f.read_text(encoding="utf-8")
            hits = [v for v in values if v.lower() in text.lower()]
            assert not hits, f"{f.relative_to(top)} holds a live identifier"
