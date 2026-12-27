"""soarshelf login / whoami / logout / submit against a scripted local HTTP server."""
import json
import socket
import sys
import threading
import types
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from soarshelf import upload_client
from soarshelf.cli import main

TOKEN = "sst_testtoken_0123456789abcdef"
DEVICE = {"deviceCode": "dev-secret", "userCode": "ABCD-EFGH", "expiresIn": 600, "interval": 5}
OK = {"accessToken": TOKEN, "tokenType": "Bearer", "expiresAt": "2027-01-01T00:00:00Z", "login": "alice"}


class FakeSite:
    """Scripted responses per (method, path); each call pops the next one. Records every request."""

    def __init__(self):
        self.base = ""
        self.script = {}
        self.requests = []

    def on(self, method, path, *responses):
        self.script.setdefault((method, path), []).extend(responses)

    def paths(self):
        return [(r["method"], r["path"]) for r in self.requests]


def _handler(fake):
    class Handler(BaseHTTPRequestHandler):
        def _serve(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else b""
            path = self.path.split("?")[0]
            fake.requests.append({"method": method, "path": path, "headers": dict(self.headers), "body": body})
            queue = fake.script.get((method, path))
            status, payload = queue.pop(0) if queue else (500, {"error": "unscripted"})
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self._serve("GET")

        def do_POST(self):
            self._serve("POST")

        def log_message(self, *args):
            pass

    return Handler


@pytest.fixture
def site(tmp_path, monkeypatch):
    fake = FakeSite()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(fake))
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    fake.base = f"http://127.0.0.1:{server.server_address[1]}"
    fake.device = dict(DEVICE, verificationUriComplete=f"{fake.base}/cli?code=ABCD-EFGH",
                       verificationUri=f"{fake.base}/cli")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for name in ("SOARSHELF_TOKEN", "SOARSHELF_SITE", "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setitem(sys.modules, "keyring", None)      # file storage unless a test installs a fake
    monkeypatch.setattr(webbrowser, "open", lambda url: False)
    sleeps = []
    monkeypatch.setattr(upload_client.time, "sleep", lambda s: sleeps.append(s))
    fake.sleeps = sleeps
    yield fake
    server.shutdown()
    server.server_close()


def _token_path(tmp_path):
    return tmp_path / "xdg" / "soarshelf" / "token"


def _signed_in(site, tmp_path):
    upload_client.save_token({"token": TOKEN, "login": "alice", "expiresAt": None, "site": site.base})
    return _token_path(tmp_path)


def _login_script(site, *token_responses):
    site.on("POST", "/api/cli/device", (201, site.device))
    for r in token_responses:
        site.on("POST", "/api/cli/token", r)


def _write(tmp_path, name, obj_or_text):
    p = tmp_path / name
    p.write_text(obj_or_text if isinstance(obj_or_text, str) else json.dumps(obj_or_text))
    return p


def test_login_waits_through_pending_then_stores_token(site, tmp_path, capsys):
    _login_script(site, (400, {"error": "authorization_pending"}), (200, OK))
    assert main(["login", "--site", site.base, "--no-browser"]) == 0
    out, err = capsys.readouterr()
    assert "Signed in as alice" in out
    assert f"Open {site.base}/cli?code=ABCD-EFGH and confirm code ABCD-EFGH" in out
    assert site.sleeps == [5, 5]
    stored = json.loads(_token_path(tmp_path).read_text())
    assert stored == {"token": TOKEN, "login": "alice", "expiresAt": "2027-01-01T00:00:00Z", "site": site.base}
    assert TOKEN not in out + err


def test_slow_down_increases_the_interval(site, tmp_path):
    _login_script(site, (400, {"error": "slow_down"}), (429, {"error": "slow_down"}),
                  (400, {"error": "authorization_pending"}), (200, OK))
    assert main(["login", "--site", site.base, "--no-browser"]) == 0
    assert site.sleeps == [5, 10, 15, 15]


@pytest.mark.parametrize("error, message", [
    ("expired_token", "expired"),
    ("access_denied", "denied"),
    ("invalid_grant", "not recognised"),
])
def test_terminal_device_errors_fail_with_exit_1(site, tmp_path, capsys, error, message):
    _login_script(site, (400, {"error": error}))
    assert main(["login", "--site", site.base, "--no-browser"]) == 1
    out, err = capsys.readouterr()
    assert message in err and "Signed in" not in out
    assert not _token_path(tmp_path).exists()


def test_no_browser_flag_never_opens_a_browser(site, monkeypatch):
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    _login_script(site, (200, OK))
    assert main(["login", "--site", site.base, "--no-browser"]) == 0
    assert opened == []


def test_login_opens_the_verification_url_by_default(site, monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    _login_script(site, (200, OK))
    assert main(["login", "--site", site.base]) == 0
    assert opened == [f"{site.base}/cli?code=ABCD-EFGH"]
    assert "Opened your browser" in capsys.readouterr().out


def test_whoami_happy_path(site, tmp_path, capsys):
    _signed_in(site, tmp_path)
    site.on("GET", "/api/cli/whoami", (200, {"login": "alice", "trust": "contributor", "canUpload": True,
                                             "reason": None, "uploadsToday": 2, "dailyLimit": 10,
                                             "expiresAt": "2027-01-01T00:00:00Z"}))
    assert main(["whoami", "--site", site.base]) == 0
    out = capsys.readouterr().out
    assert "Signed in as alice" in out and "contributor" in out and "2 of 10" in out
    assert TOKEN not in out
    assert site.requests[-1]["headers"]["Authorization"] == f"Bearer {TOKEN}"


def test_whoami_401_says_to_log_in_again(site, tmp_path, capsys):
    _signed_in(site, tmp_path)
    site.on("GET", "/api/cli/whoami", (401, {"error": "invalid_token"}))
    assert main(["whoami", "--site", site.base]) == 1
    assert "soarshelf login" in capsys.readouterr().err


def test_whoami_without_a_token_asks_to_log_in(site, capsys):
    assert main(["whoami", "--site", site.base]) == 1
    assert "soarshelf login" in capsys.readouterr().err
    assert site.requests == []


def test_logout_deletes_local_token_even_when_the_server_call_fails(site, tmp_path, capsys):
    path = _signed_in(site, tmp_path)
    site.on("POST", "/api/cli/logout", (500, {"error": "boom"}))
    assert main(["logout", "--site", site.base]) == 0
    assert not path.exists()
    err = capsys.readouterr().err
    assert f"{site.base}/cli" in err and TOKEN not in err


def test_logout_revokes_on_the_server(site, tmp_path, capsys):
    path = _signed_in(site, tmp_path)
    site.on("POST", "/api/cli/logout", (200, {"ok": True}))
    assert main(["logout", "--site", site.base]) == 0
    assert site.requests[-1]["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert not path.exists()
    assert TOKEN not in capsys.readouterr().out


def test_logout_with_nothing_stored_exits_0(site, capsys):
    assert main(["logout", "--site", site.base]) == 0
    assert "nothing to remove" in capsys.readouterr().out


def test_logout_survives_an_unreachable_site(site, tmp_path, capsys):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    dead = f"http://127.0.0.1:{sock.getsockname()[1]}"
    sock.close()
    upload_client.save_token({"token": TOKEN, "login": "alice", "expiresAt": None, "site": dead})
    assert main(["logout", "--site", dead]) == 0
    assert not _token_path(tmp_path).exists()
    assert f"{dead}/cli" in capsys.readouterr().err


def test_submit_sends_bearer_and_both_parts_without_turnstile(site, tmp_path, capsys):
    _signed_in(site, tmp_path)
    pb = _write(tmp_path, "enrich.json", {"type": "workflow_collections"})
    meta = _write(tmp_path, "meta.json", {"title": "Enrich", "useCases": ["enrichment"]})
    sid = "a" * 32
    site.on("POST", "/api/submissions", (201, {"id": sid}))
    assert main(["submit", str(pb), "--meta", str(meta), "--site", site.base]) == 0
    out = capsys.readouterr().out
    assert f"Submitted: {sid}" in out and f"{site.base}/me/{sid}" in out
    req = site.requests[-1]
    assert req["headers"]["Authorization"] == f"Bearer {TOKEN}"
    assert req["headers"]["Content-Type"].startswith("multipart/form-data; boundary=")
    body = req["body"]
    assert b'name="file"; filename="enrich.json"' in body
    assert b'name="meta"' in body and b'"title": "Enrich"' in body
    assert b"turnstile" not in body.lower()
    assert TOKEN.encode() not in body
    assert TOKEN not in out


def test_submit_401_asks_to_log_in(site, tmp_path, capsys):
    _signed_in(site, tmp_path)
    pb = _write(tmp_path, "x.json", "{}")
    meta = _write(tmp_path, "meta.json", "{}")
    site.on("POST", "/api/submissions", (401, {"error": "invalid_token"}))
    assert main(["submit", str(pb), "--meta", str(meta), "--site", site.base]) == 1
    assert "soarshelf login" in capsys.readouterr().err


def test_submit_403_prints_the_server_error(site, tmp_path, capsys):
    _signed_in(site, tmp_path)
    pb = _write(tmp_path, "x.json", "{}")
    meta = _write(tmp_path, "meta.json", "{}")
    site.on("POST", "/api/submissions", (403, {"error": "your account may not upload yet"}))
    assert main(["submit", str(pb), "--meta", str(meta), "--site", site.base]) == 1
    err = capsys.readouterr().err
    assert "your account may not upload yet" in err and TOKEN not in err


def test_submit_rejects_a_non_object_meta_without_calling_the_server(site, tmp_path, capsys):
    _signed_in(site, tmp_path)
    pb = _write(tmp_path, "x.json", "{}")
    meta = _write(tmp_path, "meta.json", "[1, 2]")
    assert main(["submit", str(pb), "--meta", str(meta), "--site", site.base]) == 1
    assert "JSON object" in capsys.readouterr().err
    assert site.requests == []


def test_token_file_is_0600_in_a_0700_directory(site, tmp_path):
    upload_client.save_token({"token": TOKEN, "login": "alice", "expiresAt": None, "site": site.base})
    path = _token_path(tmp_path)
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.parent.stat().st_mode & 0o777 == 0o700
    assert [p.name for p in path.parent.iterdir()] == ["token"]


def test_env_token_wins_over_the_file_and_is_never_written(site, tmp_path, monkeypatch):
    _signed_in(site, tmp_path)
    monkeypatch.setenv("SOARSHELF_TOKEN", "sst_from_env")
    site.on("GET", "/api/cli/whoami", (200, {"login": "bob", "trust": "new", "canUpload": False,
                                             "reason": "new account", "uploadsToday": 0, "dailyLimit": 3,
                                             "expiresAt": None}))
    assert main(["whoami", "--site", site.base]) == 0
    assert site.requests[-1]["headers"]["Authorization"] == "Bearer sst_from_env"
    assert "sst_from_env" not in _token_path(tmp_path).read_text()


def test_env_token_is_not_written_to_disk_by_submit(site, tmp_path, monkeypatch):
    monkeypatch.setenv("SOARSHELF_TOKEN", "sst_from_env")
    pb = _write(tmp_path, "x.json", "{}")
    meta = _write(tmp_path, "meta.json", "{}")
    site.on("POST", "/api/submissions", (201, {"id": "b" * 32}))
    assert main(["submit", str(pb), "--meta", str(meta), "--site", site.base]) == 0
    assert not (tmp_path / "xdg").exists()


def test_keyring_is_used_when_available(site, tmp_path, monkeypatch):
    store = {}
    fake = types.ModuleType("keyring")
    fake.set_password = lambda service, user, value: store.__setitem__((service, user), value)
    fake.get_password = lambda service, user: store.get((service, user))
    fake.delete_password = lambda service, user: store.pop((service, user), None)
    monkeypatch.setitem(sys.modules, "keyring", fake)

    _login_script(site, (200, OK))
    assert main(["login", "--site", site.base, "--no-browser"]) == 0
    assert json.loads(store[("soarshelf", site.base)])["token"] == TOKEN
    assert not _token_path(tmp_path).exists()

    site.on("GET", "/api/cli/whoami", (200, {"login": "alice", "trust": "new", "canUpload": True,
                                             "reason": None, "uploadsToday": 0, "dailyLimit": 3,
                                             "expiresAt": None}))
    assert main(["whoami", "--site", site.base]) == 0
    assert site.requests[-1]["headers"]["Authorization"] == f"Bearer {TOKEN}"

    assert main(["logout", "--site", site.base]) == 0
    assert ("soarshelf", site.base) not in store


def test_site_comes_from_env_when_the_flag_is_absent(site, tmp_path, monkeypatch):
    _signed_in(site, tmp_path)
    monkeypatch.setenv("SOARSHELF_SITE", site.base + "/")
    site.on("GET", "/api/cli/whoami", (401, {"error": "invalid_token"}))
    assert main(["whoami"]) == 1
    assert site.paths() == [("GET", "/api/cli/whoami")]


def test_token_never_appears_in_output_on_failure(site, tmp_path, capsys):
    _signed_in(site, tmp_path)
    site.on("GET", "/api/cli/whoami", (500, {"error": "database down"}))
    assert main(["whoami", "--site", site.base]) == 1
    out, err = capsys.readouterr()
    assert TOKEN not in out + err and "database down" in err


def test_an_update_starts_from_the_listing_on_the_site(monkeypatch, tmp_path):
    import io

    seen = []

    def fake(req, timeout=0):
        assert req.get_header("User-agent") == upload_client.USER_AGENT   # the site answers 403 without it
        seen.append(req.full_url)
        return io.BytesIO(b"title: Demo\nsummary: S\nversion: 1.2.3\nuse_cases: [a, b, c, d]\n")

    monkeypatch.setattr("urllib.request.urlopen", fake)
    form = upload_client.meta_from_item("demo", tmp_path / "x.json", None, None, "https://shelf.example.com")
    assert seen == ["https://shelf.example.com/data/meta/demo.yaml"]
    assert (form["title"], form["version"], form["useCases"]) == ("Demo", "1.2.4", ["a", "b", "c"])
