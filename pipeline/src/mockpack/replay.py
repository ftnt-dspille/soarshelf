"""Serve mockpack packs with no vendor: a vendor-neutral fake service for connectors and tests.

Three ways in, one engine:

  * `replaying(case, pack)` patches requests.Session.send for one case (unit tests, in-process).
  * `make_server(packs)` is one stdlib HTTP(S) server for any number of packs (`mockpack serve`). A pack is
    addressed by its name as the first path segment:  http://host:port/<pack>/...  Connectors reach it through
    their base-URL configuration fields (see docs/MOCKS.md); nothing else changes in the connector.
  * `/_mock/...` admin routes: packs, cases, select (pin one case and serve its steps in order), state, reset.

Per request, in order:
  1. a recorded error stub for this request (status 400 or more) is served first, so refusals replay exactly;
  2. the pack's auth profile answers its own sign-in traffic (OAuth2 token, discovery, device code, login);
  3. the profile rejects a request without a valid credential (401);
  4. the pack's permission rules answer 403 naming the missing permission;
  5. the next unused stored stub for this request (in step order), else the last match (sticky), else a miss.

A pack's `mounts` are path prefixes a connector adds for one vendor service (for example /login for the sign-in
host, /graph); they are stripped before matching, and the unstripped path is matched too.
"""

from __future__ import annotations

import base64
import contextlib
import http
import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import requests

from .auth import make_profile
from .record import load_connector
from .stubs import load_pack, shape


@dataclass
class Pack:
    name: str
    top: Path | None
    meta: dict
    cases: dict
    profile: object
    mounts: list
    permissions: list
    problems: list = field(default_factory=list)


def load_pack_dir(top: Path, name: str | None = None) -> Pack:
    meta, cases, problems = load_pack(top)
    return Pack(name=name or meta.get("pack") or top.name, top=top, meta=meta, cases=cases,
                profile=make_profile(meta.get("auth")), mounts=list(meta.get("mounts") or []),
                permissions=list(meta.get("permissions") or []), problems=problems)


def strip_mounts(path: str, mounts: list) -> str:
    for m in mounts:
        m = "/" + str(m).strip("/")
        if path == m or path.startswith(m + "/"):
            return path[len(m):] or "/"
    return path


def _render(resp: dict) -> tuple[int, dict, bytes]:
    status = int(resp["status"])
    headers = dict(resp.get("headers") or {})
    enc, body = resp.get("body_encoding", "json"), resp.get("body")
    if enc == "json":
        data = json.dumps(body).encode("utf-8")
        headers.setdefault("Content-Type", "application/json")
    elif enc == "base64":
        data = base64.b64decode(body or "")
    else:
        data = (body or "").encode("utf-8")
    return status, headers, data


def _json(status: int, obj: object) -> tuple[int, dict, bytes]:
    return status, {"Content-Type": "application/json"}, json.dumps(obj).encode("utf-8")


@dataclass
class Replay:
    """One case's stored exchanges served for one pack. `used`, `misses` and `repeats` feed the case check."""
    case: dict
    pack: Pack
    used: list = field(default_factory=list)
    misses: list = field(default_factory=list)
    repeats: list = field(default_factory=list)

    def __post_init__(self):
        self.exchanges = self.case.get("exchanges") or []
        self.used = [False] * len(self.exchanges)

    @staticmethod
    def _same_any(ex: dict, method: str, raw: str, stripped: str) -> bool:
        if ex["request"]["method"].upper() != method:
            return False
        want = unquote(ex["request"]["path"])
        return want in (unquote(raw), unquote(stripped))

    def _take(self, method, raw, stripped, only_error=False):
        for i, ex in enumerate(self.exchanges):
            if self.used[i]:
                continue
            if only_error and int(ex["response"]["status"]) < 400:
                continue
            if self._same_any(ex, method, raw, stripped):
                self.used[i] = True
                return ex
        return None

    def respond(self, method: str, path: str, base: str, body: bytes | None = None,
                headers: dict | None = None) -> tuple[int, dict, bytes]:
        """`path` is the request path inside the pack (no pack name), `base` the scheme://host[/pack] it came to."""
        method = method.upper()
        headers = headers or {}
        body = body or b""
        stripped = strip_mounts(path, self.pack.mounts)
        ex = self._take(method, path, stripped, only_error=True)
        if ex is not None:
            return _render(ex["response"])
        routed = self.pack.profile.auth_route(method, stripped, base, body, headers)
        if routed is not None:
            return routed
        challenge = self.pack.profile.challenge(method, stripped, headers, body)
        if challenge is not None:
            return challenge
        lacking = _lacking(self.pack, method, stripped, headers)
        if lacking:
            return _json(403, {"error": {"code": "Authorization_RequestDenied",
                                         "message": f"Insufficient privileges to complete the operation. "
                                                    f"Missing permission: {lacking}."}})
        ex = self._take(method, path, stripped)
        if ex is not None:
            return _render(ex["response"])
        same = [e for e in self.exchanges if self._same_any(e, method, path, stripped)]
        if same:
            self.repeats.append(f"{method} {path}")
            return _render(same[-1]["response"])
        self.misses.append(f"{method} {path}")
        return _json(404, {"error": {"code": "MockMiss", "message": "no recorded exchange for this request"}})

    def problems(self) -> list[str]:
        out = []
        if self.misses:
            out.append(f"{len(self.misses)} request(s) had no recorded exchange: {', '.join(self.misses[:3])}")
        if self.repeats:
            out.append(f"{len(self.repeats)} request(s) went beyond the recording: {', '.join(self.repeats[:3])}")
        unused = sum(1 for u in self.used if not u)
        if unused:
            out.append(f"{unused} recorded exchange(s) were never replayed")
        return out


def _lacking(pack: Pack, method: str, stripped: str, headers: dict) -> str | None:
    rules = [r for r in pack.permissions
             if str(r.get("method", "GET")).upper() == method and stripped.startswith(str(r.get("path_prefix", "/")))]
    if not rules:
        return None
    granted = pack.profile.granted(headers)
    if "*" in granted:
        return None
    for rule in rules:
        if rule.get("required") and rule["required"] not in granted:
            return rule["required"]
    return None


def replay_config(case: dict) -> dict:
    """The case's connector config with redacted secrets replaced by fixed replay values."""
    cfg = dict(case.get("config") or {})
    for key, value in list(cfg.items()):
        if value == "REDACTED":
            cfg[key] = "REPLAY-" + key.upper().replace("_", "-")
    return cfg


def to_response(status: int, headers: dict, data: bytes, request) -> requests.Response:
    resp = requests.Response()
    resp.status_code = status
    resp.reason = http.HTTPStatus(status).phrase if status in http.HTTPStatus._value2member_map_ else ""
    resp.headers = requests.structures.CaseInsensitiveDict(headers)
    resp._content = data
    resp.encoding = "utf-8"
    resp.url = request.url
    resp.request = request
    return resp


@contextlib.contextmanager
def replaying(case: dict, pack: Pack):
    """Route every requests call made inside the block to the case's stored exchanges for `pack`."""
    engine = Replay(case, pack)
    original = requests.sessions.Session.send

    def send(session, request, **kwargs):
        parts = urlsplit(request.url)
        body = request.body.encode("utf-8") if isinstance(request.body, str) else request.body
        status, headers, data = engine.respond(request.method, parts.path, f"{parts.scheme}://{parts.netloc}",
                                                body, dict(request.headers or {}))
        return to_response(status, headers, data, request)

    requests.sessions.Session.send = send
    try:
        yield engine
    finally:
        requests.sessions.Session.send = original


@dataclass
class Outcome:
    result: object
    error: BaseException | None
    engine: Replay


def run_case(top: Path, case: dict, pack: Pack | None = None) -> Outcome:
    pack = pack or load_pack_dir(top)
    connector = load_connector(top)
    with replaying(case, pack) as engine:
        try:
            result, error = connector.execute(replay_config(case), case["operation"], case.get("params") or {}), None
        except Exception as exc:  # the recorded error is the expectation, compared by the caller
            result, error = None, exc
    return Outcome(result, error, engine)


def check_case(top: Path, case: dict, pack: Pack | None = None) -> list[str]:
    """Replay one case through its operation. Returns problems (empty when the replay matches the recording)."""
    out = run_case(top, case, pack)
    problems = out.engine.problems()
    if case["kind"] == "success":
        if out.error is not None:
            problems.append(f"expected success, the operation raised {type(out.error).__name__}")
        elif case.get("result") is not None:
            got = json.loads(json.dumps(out.result, default=str))
            if shape(got) != shape(case["result"]):
                problems.append("result shape differs from the recording")
    else:
        returned = (out.result or {}).get("status_code") if isinstance(out.result, dict) else None
        if out.error is None and not (isinstance(returned, int) and returned >= 400):
            problems.append("expected an error, the operation returned a result")
        elif out.error is not None and case.get("error") and type(out.error).__name__ != case["error"].get("type"):
            problems.append(f"expected {case['error'].get('type')}, got {type(out.error).__name__}")
    return problems


# -- HTTP server ----------------------------------------------------------------------------------------

class _State:
    def __init__(self, packs: dict[str, Pack], tls: bool):
        self.packs = packs
        self.tls = tls
        self.engine: Replay | None = None
        self.active: tuple[str, str, str] | None = None
        self.lock = threading.Lock()

    def select(self, pack: str, operation: str, case: str) -> None:
        if pack not in self.packs or (operation, case) not in self.packs[pack].cases:
            raise KeyError(f"no case {pack} {operation}/{case}")
        self.engine = Replay(self.packs[pack].cases[(operation, case)], self.packs[pack])
        self.active = (pack, operation, case)

    def sticky(self, pack: Pack, method: str, path: str, stripped: str, query: dict):
        """No case pinned: answer from a stored step of any case in the pack; prefer a query match."""
        def key_query(q: dict) -> dict:
            return {k: v for k, v in q.items() if k.lower() != "clientrequestid"}
        same, exact = [], []
        for key in sorted(pack.cases):
            for ex in pack.cases[key].get("exchanges") or []:
                if Replay._same_any(ex, method, path, stripped):
                    same.append(ex)
                    if key_query(ex["request"].get("query") or {}) == key_query(query):
                        exact.append(ex)
        pick = (exact or same or [None])[0]
        if pick is None:
            return _json(404, {"error": {"code": "MockMiss", "message": f"no stored exchange for {method} {path}"}})
        return _render(pick["response"])


def _handler(state: _State):
    class Handler(BaseHTTPRequestHandler):
        server_version = "mockpack/1"

        def log_message(self, *args):
            pass

        def _send(self, status: int, data: bytes, headers: dict) -> None:
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, str(v))
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _route(self, method: str) -> None:
            parsed = urlsplit(self.path)
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0)) if self.headers.get("Content-Length") else b""
            with state.lock:
                if parsed.path.startswith("/_mock/"):
                    return self._admin(method, parsed.path, body)
                pack_name, _, rest = parsed.path.lstrip("/").partition("/")
                pack = state.packs.get(pack_name)
                path = "/" + rest
                if pack is None and len(state.packs) == 1:
                    # One pack served: its name is optional, so a connector whose host setting takes no path
                    # (for example graph_host) can point straight at the server.
                    pack_name, pack, path = next(iter(state.packs.items())) + (parsed.path or "/",)
                if pack is None:
                    return self._send(*_json(404, {"error": {"code": "NoSuchPack",
                                                             "message": f"no pack named {pack_name!r} is served here"}}))
                scheme = "https" if state.tls else "http"
                base = f"{scheme}://{self.headers.get('Host', '')}/{pack_name}"
                headers = dict(self.headers.items())
                if state.engine is not None and state.active and state.active[0] == pack_name:
                    status, out_headers, data = state.engine.respond(method, path, base, body, headers)
                else:
                    stripped = strip_mounts(path, pack.mounts)
                    query = {k: v[0] for k, v in parse_qs(parsed.query).items()}
                    engine = Replay({"exchanges": []}, pack)
                    routed = pack.profile.auth_route(method, stripped, base, body, headers)
                    if routed is not None:
                        status, out_headers, data = routed
                    else:
                        challenge = pack.profile.challenge(method, stripped, headers, body)
                        lacking = _lacking(pack, method, stripped, headers)
                        if challenge is not None:
                            status, out_headers, data = challenge
                        elif lacking:
                            status, out_headers, data = _json(403, {"error": {"code": "Authorization_RequestDenied",
                                "message": f"Insufficient privileges to complete the operation. "
                                           f"Missing permission: {lacking}."}})
                        else:
                            status, out_headers, data = state.sticky(pack, method, path, stripped, query)
                    del engine
                return self._send(status, data, out_headers)

        def _admin(self, method: str, path: str, body: bytes) -> None:
            with state.lock:
                if path == "/_mock/packs" and method == "GET":
                    return self._send(*_json(200, [{"pack": n, "cases": len(p.cases), "auth": p.profile.name,
                                                    "problems": p.problems} for n, p in sorted(state.packs.items())]))
                if path == "/_mock/cases" and method == "GET":
                    return self._send(*_json(200, [{"pack": n, "operation": o, "case": c, "kind": m["kind"],
                                                    "provenance": m["provenance"]}
                                                   for n, p in sorted(state.packs.items())
                                                   for (o, c), m in sorted(p.cases.items())]))
                if path == "/_mock/select" and method == "POST":
                    try:
                        req = json.loads(body or b"{}")
                        state.select(req.get("pack", ""), req.get("operation", ""), req.get("case", ""))
                    except (ValueError, KeyError) as exc:
                        return self._send(*_json(400, {"error": {"code": "BadSelect", "message": str(exc)}}))
                    return self._send(*_json(200, {"active": list(state.active)}))
                if path == "/_mock/state" and method == "GET":
                    eng = state.engine
                    return self._send(*_json(200, {"active": list(state.active) if state.active else None,
                                                   "misses": eng.misses if eng else [],
                                                   "repeats": eng.repeats if eng else [],
                                                   "unused": sum(1 for u in eng.used if not u) if eng else 0}))
                if path == "/_mock/reset" and method == "POST":
                    state.engine, state.active = None, None
                    return self._send(*_json(200, {"active": None}))
                return self._send(*_json(404, {"error": {"code": "NoSuchMockRoute"}}))

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_PUT(self):
            self._route("PUT")

        def do_PATCH(self):
            self._route("PATCH")

        def do_DELETE(self):
            self._route("DELETE")

    return Handler


def make_server(packs: list[Path], port: int = 0, host: str = "127.0.0.1", cert: Path | None = None,
                key: Path | None = None) -> ThreadingHTTPServer:
    """One server for every pack directory in `packs` (each is a tests/mockpack folder)."""
    loaded = {}
    for top in packs:
        p = load_pack_dir(top)
        loaded[p.name] = p
    state = _State(loaded, tls=bool(cert and key))
    server = ThreadingHTTPServer((host, port), _handler(state))
    if cert and key:
        import ssl
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.state = state
    return server


def serve_forever(packs: list[Path], port: int, host: str, cert: Path | None, key: Path | None) -> None:
    server = make_server(packs, port, host, cert, key)
    names = ", ".join(sorted(server.state.packs))
    print(f"mockpack on {'https' if cert and key else 'http'}://{host}:{server.server_address[1]} "
          f"packs: {names}", flush=True)
    server.serve_forever()
