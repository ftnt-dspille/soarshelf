"""Record real vendor responses into response-mock files (format and rules: docs/MOCKS.md).

The recorder loads the connector package in-process, runs each planned case against the real vendor with the
connector's own HTTP layer (requests), captures every exchange, sanitizes it and writes one file per case.

Safety:
  * Read-only by default. Any request that is not GET/HEAD/OPTIONS, and not a $batch made only of GET
    sub-requests, is refused before it is sent. Auth exchanges (token, device code) are allowed.
  * A case that must write says so in the plan (`"read_only": false`), names its throwaway object ids
    (`"throwaway_ids"`), and the run needs --allow-writes. The write is refused unless its URL holds one of those ids.
  * Credentials come from an env file read in-process (never printed, never written). Every env value of six
    characters or more is checked against the finished file; a hit aborts the write.
"""

from __future__ import annotations

import base64
import contextlib
import importlib
import json
import logging
import re
import sys
import types
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import requests

from .sanitize import Sanitizer, assert_clean, LeakError  # noqa: F401 (LeakError re-exported for callers)
from .stubs import FORMAT, PACK_DIR, pack_dir, write_case

# Auth traffic: allowed to POST (token, device code); its metadata GETs are not stored (replay synthesizes them).
AUTH_PATH = re.compile(r"/(oauth2|oauth|devicecode|discovery|\.well-known)/")
METADATA_PATH = re.compile(r"/(\.well-known|discovery)/")
READ_METHODS = {"GET", "HEAD", "OPTIONS"}
DEFAULT_MAX_ITEMS = 50
TEXT_LIMIT = 32768  # characters of a text body kept (e.g. the Graph $metadata XML is ~2 MB); the cut is noted
EXPECTED_VARIANT_STATUS = {"400": 400, "401": 401, "403": 403, "404": 404, "409": 409, "429": 429}

_LOADED: dict[str, object] = {}


class RecordRefused(RuntimeError):
    """The plan asked for something the recorder will not do (a write without consent, a missing env value)."""


class RecordMismatch(RuntimeError):
    """The live run did not produce what the plan says the case is (for example a success that raised)."""


# -- connector loading ------------------------------------------------------------------------------

def install_sdk_stub() -> None:
    """Provide the FortiSOAR SDK names the connectors import, unless the real SDK is importable."""
    try:
        import connectors.core.connector  # noqa: F401
        return
    except ImportError:
        pass
    if "connectors.core.connector" in sys.modules:
        return

    class ConnectorError(Exception):
        pass

    class Connector:
        pass

    root = types.ModuleType("connectors")
    core = types.ModuleType("connectors.core")
    mod = types.ModuleType("connectors.core.connector")
    mod.ConnectorError = ConnectorError
    mod.Connector = Connector
    mod.get_logger = logging.getLogger
    root.core, core.connector = core, mod
    sys.modules.update({"connectors": root, "connectors.core": core, "connectors.core.connector": mod})


def load_connector(top: Path):
    """An instance of the package's Connector subclass, loaded under a unique importable name."""
    key = str(top.resolve())
    if key in _LOADED:
        return _LOADED[key]
    install_sdk_stub()
    name = "soarshelf_mock_" + re.sub(r"\W", "_", top.name)
    pkg = types.ModuleType(name)
    pkg.__path__ = [str(top)]
    pkg.__package__ = name
    sys.modules[name] = pkg
    mod = importlib.import_module(name + ".connector")
    base = sys.modules["connectors.core.connector"].Connector
    cls = next(v for v in vars(mod).values()
               if isinstance(v, type) and issubclass(v, base) and v.__module__ == mod.__name__)
    _LOADED[key] = cls()
    return _LOADED[key]


# -- env and plan ------------------------------------------------------------------------------------

def load_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines. Quotes are stripped here, never by a shell, so a value with $ survives intact."""
    env: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        env[key.strip()] = value
    return env


def resolve(value: object, env: dict[str, str]) -> object:
    """Replace "$env:NAME" strings with the env file's value. The plan itself never holds a secret."""
    if isinstance(value, dict):
        return {k: resolve(v, env) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve(v, env) for v in value]
    if isinstance(value, str) and value.startswith("$env:"):
        name = value[len("$env:"):]
        if not env.get(name):
            raise RecordRefused(f"the env file has no value for {name}")
        return env[name]
    return value


SENSITIVE_ENV = re.compile(r"SECRET|PASSW|TOKEN|KEY|TENANT|CLIENT|UPN|USER|CERT|THUMB|PRIVATE|SITE_URL|DOMAIN|CONVERSATION", re.I)


def forbidden_values(env: dict[str, str], plan: dict) -> list[str]:
    """Env values that must not appear in any written file: the ones the plan references, and any whose
    name says it is a credential or an identifier. Ordinary settings are not scanned for (too many false hits)."""
    referenced = set(re.findall(r"\$env:([A-Za-z0-9_]+)", json.dumps(plan)))
    return [v for k, v in env.items() if len(v) >= 6 and (k in referenced or SENSITIVE_ENV.search(k))]


def load_plan(top: Path, plan_path: Path | None = None) -> dict:
    path = plan_path or (pack_dir(top) / "recording.json")
    return json.loads(path.read_text(encoding="utf-8"))


# -- capture -----------------------------------------------------------------------------------------

def _header(headers: dict, name: str) -> str:
    for k, v in headers.items():
        if str(k).lower() == name:
            return str(v)
    return ""


def _body_of(raw, ctype: str):
    if raw is None:
        return None
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)
    if not text:
        return None
    if "json" in ctype.lower() or text.lstrip()[:1] in "[{":
        try:
            return json.loads(text)
        except ValueError:
            pass
    if "x-www-form-urlencoded" in ctype.lower():
        return dict(parse_qsl(text, keep_blank_values=True))
    return text


def _response_body(content: bytes, ctype: str):
    if "json" in ctype.lower():
        try:
            return json.loads(content.decode("utf-8")), "json"
        except ValueError:
            pass
    try:
        return content.decode("utf-8"), "text"
    except UnicodeDecodeError:
        return base64.b64encode(content).decode("ascii"), "base64"


def _truncate(value: object, limit: int, trail: list, path: str = "$") -> object:
    """Keep the first `limit` items of each list and note what was cut (the shape is unchanged)."""
    if isinstance(value, list):
        if len(value) > limit:
            trail.append({"path": path, "kept": limit, "total": len(value)})
            value = value[:limit]
        return [_truncate(v, limit, trail, path + "[]") for v in value]
    if isinstance(value, dict):
        return {k: _truncate(v, limit, trail, f"{path}.{k}") for k, v in value.items()}
    return value


class Recorder:
    """Context manager that captures every requests exchange made by the connector while it runs."""

    def __init__(self, *, allow_write_ids: tuple[str, ...] = ()):
        self.raw: list[dict] = []
        self.allow_write_ids = tuple(i for i in allow_write_ids if i)
        self.refused: str | None = None

    def _guard(self, request) -> None:
        method = request.method.upper()
        path = urlsplit(request.url).path
        if method in READ_METHODS or AUTH_PATH.search(path):
            return
        if method == "POST" and ("$batch" in path or "%24batch" in path):
            try:
                subs = json.loads(request.body or "{}").get("requests") or []
            except (ValueError, AttributeError, TypeError):
                subs = []
            if subs and all(isinstance(s, dict) and str(s.get("method", "GET")).upper() in READ_METHODS
                            for s in subs):
                return
        if any(i in request.url for i in self.allow_write_ids):
            return
        self.refused = (f"{method} {path} is not read-only: the case must set read_only false, name its "
                        f"throwaway_ids, and run with --allow-writes")
        raise RecordRefused(self.refused)

    @contextlib.contextmanager
    def active(self):
        original = requests.sessions.Session.send
        recorder = self

        def send(session, request, **kwargs):
            recorder._guard(request)
            response = original(session, request, **kwargs)
            recorder.raw.append(dict(
                method=request.method.upper(), url=request.url, req_headers=dict(request.headers or {}),
                req_body=request.body, status=response.status_code,
                resp_headers=dict(response.headers), resp_content=response.content))
            return response

        requests.sessions.Session.send = send
        try:
            yield self
        finally:
            requests.sessions.Session.send = original


def build_exchange(raw: dict, san: Sanitizer, limit: int) -> dict:
    url = urlsplit(raw["url"])
    req_ctype = _header(raw["req_headers"], "content-type")
    resp_ctype = _header(raw["resp_headers"], "content-type")
    trail: list = []
    body, encoding = _response_body(raw["resp_content"], resp_ctype)
    body = _truncate(body, limit, trail)
    if isinstance(body, str) and len(body) > TEXT_LIMIT:
        trail.append({"path": "$", "kind": "text", "kept": TEXT_LIMIT, "total": len(body)})
        body = body[:TEXT_LIMIT]
    req_body = _body_of(raw["req_body"], req_ctype)
    response = {"status": raw["status"], "headers": san.headers(raw["resp_headers"], response=True),
                "body": san.obj(body), "body_encoding": encoding}
    if trail:
        response["truncated"] = trail
    return {
        "auth": bool(AUTH_PATH.search(url.path)),
        "request": {
            "method": raw["method"],
            "host": san.text(url.netloc),
            "path": san.text(url.path),
            "query": san.obj(dict(parse_qsl(url.query, keep_blank_values=True))),
            "headers": san.headers(raw["req_headers"]),
            "body": san.obj(req_body) if req_body is not None else None,
        },
        "response": response,
    }


def _jsonable(value: object) -> object:
    return json.loads(json.dumps(value, default=str))


# -- one case ----------------------------------------------------------------------------------------

def _info(top: Path) -> dict:
    return json.loads((top / "info.json").read_text(encoding="utf-8"))


def record_case(top: Path, env: dict[str, str], plan: dict, spec: dict, *, allow_writes: bool = False,
                max_items: int = DEFAULT_MAX_ITEMS, scrub_terms: tuple[str, ...] = ()) -> tuple[dict, Path]:
    """Run one planned case live and return (mock dict, path it would be written to). Writes nothing."""
    op, case, kind = spec["operation"], spec["case"], spec["kind"]
    variant = spec.get("variant", "normal")
    data_class = spec.get("data_class") or plan.get("data_class") or "tenant"
    cfg = resolve({**(plan.get("connector_config") or {}), **(spec.get("config") or {})}, env)
    params = resolve(spec.get("params") or {}, env)
    write_ids = [str(resolve(x, env)) for x in spec.get("throwaway_ids") or []] if allow_writes else []
    if not spec.get("read_only", True) and not allow_writes:
        raise RecordRefused(f"{op}/{case} writes; run with --allow-writes to record it")

    connector = load_connector(top)
    rec = Recorder(allow_write_ids=tuple(write_ids))
    result, error = None, None
    with rec.active():
        try:
            result = connector.execute(cfg, op, params)
        except Exception as exc:  # the connector wraps vendor errors; the message is kept, sanitized below
            error = {"type": type(exc).__name__, "message": str(exc)}
    if rec.refused:
        raise RecordRefused(rec.refused)

    san = Sanitizer(keep_public_ips=data_class == "public", terms=tuple(scrub_terms))
    exchanges = [build_exchange(r, san, max_items) for r in rec.raw
                 if not (r["method"] == "GET" and METADATA_PATH.search(urlsplit(r["url"]).path))]
    statuses = {ex["response"]["status"] for ex in exchanges}
    if kind == "success" and error is not None:
        raise RecordMismatch(f"{op}/{case}: planned as success, but the operation raised {error['type']}")
    if kind == "error":
        if error is None and not any(s >= 400 for s in statuses):
            raise RecordMismatch(f"{op}/{case}: planned as an error, but the operation returned without one")
        want = EXPECTED_VARIANT_STATUS.get(variant)
        if want is not None and want not in statuses:
            raise RecordMismatch(f"{op}/{case}: expected a live {want} from the vendor; saw {sorted(statuses)}")
        if variant == "5xx" and not any(500 <= s < 600 for s in statuses):
            raise RecordMismatch(f"{op}/{case}: expected a live 5xx from the vendor; saw {sorted(statuses)}")

    info = _info(top)
    trail: list = []
    mock = {
        "format": FORMAT,
        "connector": info.get("name"),
        "connector_version": info.get("version"),
        "operation": op,
        "case": case,
        "variant": variant,
        "kind": kind,
        "provenance": "recorded",
        "data_class": data_class,
        "source": plan.get("source") or {},
        "note": spec.get("note", ""),
        "config": san.obj({k: v for k, v in cfg.items()}),
        "params": san.obj(params),
        "exchanges": exchanges,
        "result": san.obj(_truncate(_jsonable(result), max_items, trail)) if result is not None else None,
        "error": san.obj(error) if error else None,
    }
    if trail:
        mock["result_truncated"] = trail
    return mock, pack_dir(top)


def write_mock(mock: dict, top: Path, forbidden: list[str]) -> list[Path]:
    """Write the case's WireMock stubs into the connector's pack. Refuses (writes nothing) on any leak."""
    return write_case(top, mock, forbidden)
