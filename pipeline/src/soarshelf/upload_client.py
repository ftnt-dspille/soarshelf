"""Sign-in and upload client for the soarshelf site (``soarshelf login|whoami|logout|submit``).

Stdlib only: HTTP goes through urllib and the multipart body is built by hand. The optional
``keyring`` package, when installed, holds the token in the OS keychain; otherwise the token
lives in a 0600 file under ``$XDG_CONFIG_HOME/soarshelf/token``. ``SOARSHELF_TOKEN`` wins over both
and is never written anywhere.
"""
from __future__ import annotations

import contextlib
import importlib
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import SITE_URL

DEFAULT_SITE = SITE_URL
KEYRING_SERVICE = "soarshelf"
CLIENT_ID = "soarshelf-cli"
USER_AGENT = "soarshelf-cli"
_TIMEOUT = 30

_LOGIN_FAILURES = {
    "expired_token": "the sign-in code expired; run `soarshelf login` again",
    "access_denied": "sign-in was denied on the site",
    "invalid_grant": "the sign-in was not recognised; run `soarshelf login` again",
}
_SIGNED_OUT = "your sign-in is no longer valid (expired or revoked); run `soarshelf login`"


class UploadError(Exception):
    """A failure with a message fit for the user. Never contains the token."""


@dataclass(frozen=True)
class Credentials:
    token: str = field(repr=False)
    site: str
    login: str | None = None
    stored: bool = True            # False when the token came from SOARSHELF_TOKEN


# ---------------------------------------------------------------- site and paths

def resolve_site(site: str | None, env: Mapping[str, str] | None = None) -> str:
    """--site, else $SOARSHELF_SITE, else the public site. Returned without a trailing slash."""
    env = os.environ if env is None else env
    raw = site or env.get("SOARSHELF_SITE") or DEFAULT_SITE
    base = raw.strip().rstrip("/")
    if not base.startswith(("https://", "http://")):
        raise UploadError(f"the site must be an http(s) URL, not {raw!r}")
    return base


def config_dir(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "soarshelf"


def token_file(env: Mapping[str, str] | None = None) -> Path:
    return config_dir(env) / "token"


# ---------------------------------------------------------------- token storage

def _keyring():
    """The keyring module when the optional package is installed, else None."""
    try:
        return importlib.import_module("keyring")
    except ImportError:
        return None


def _parse_record(raw: str | None, site: str) -> Credentials | None:
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("token"), str) or data.get("site") != site:
        return None
    return Credentials(token=data["token"], site=site, login=data.get("login"))


def load_token(site: str, env: Mapping[str, str] | None = None) -> Credentials | None:
    env = os.environ if env is None else env
    env_token = (env.get("SOARSHELF_TOKEN") or "").strip()
    if env_token:
        return Credentials(token=env_token, site=site, stored=False)
    kr = _keyring()
    if kr is not None:
        found = None
        with contextlib.suppress(Exception):      # no usable keyring backend: fall through to the file
            found = _parse_record(kr.get_password(KEYRING_SERVICE, site), site)
        if found is not None:
            return found
    try:
        raw = token_file(env).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    return _parse_record(raw, site)


def _write_private(path: Path, text: str) -> None:
    """Write text so the file is 0600 from its first byte, then swap it in atomically."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()
        raise


def save_token(record: dict, env: Mapping[str, str] | None = None) -> str:
    """Store {"token","login","expiresAt","site"}. Returns where it went, for the message."""
    kr = _keyring()
    if kr is not None:
        with contextlib.suppress(Exception):      # no usable keyring backend: fall back to the file
            kr.set_password(KEYRING_SERVICE, record["site"], json.dumps(record))
            return "the system keyring"
    path = token_file(env)
    _write_private(path, json.dumps(record))
    return str(path)


def delete_token(site: str, env: Mapping[str, str] | None = None) -> None:
    kr = _keyring()
    if kr is not None:
        with contextlib.suppress(Exception):
            kr.delete_password(KEYRING_SERVICE, site)
    with contextlib.suppress(FileNotFoundError):
        token_file(env).unlink()


# ---------------------------------------------------------------- HTTP

def _json(obj) -> bytes:
    return json.dumps(obj).encode("utf-8")


def _call(method: str, url: str, *, token: str | None = None, body: bytes | None = None,
          content_type: str | None = None) -> tuple[int, dict]:
    """One request. Returns (status, JSON object or {}). Raises UploadError only when no HTTP answer came back."""
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=_TIMEOUT) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    except (urllib.error.URLError, OSError) as exc:
        raise UploadError(f"could not reach the site: {getattr(exc, 'reason', exc)}") from None
    try:
        payload = json.loads(raw) if raw else {}
    except ValueError:
        payload = {}
    return status, payload if isinstance(payload, dict) else {}


def _error_text(status: int, payload: dict) -> str:
    err = payload.get("error")
    return err if isinstance(err, str) and err else f"HTTP {status}"


def _multipart(parts: list[tuple[str, str | None, str, bytes]]) -> tuple[bytes, str]:
    """multipart/form-data body from (name, filename or None, content type, payload) parts."""
    boundary = secrets.token_hex(16)
    chunks = []
    for name, filename, ctype, payload in parts:
        disp = f'form-data; name="{name}"'
        if filename is not None:
            safe = filename.replace('"', "_").replace("\\", "_").replace("\r", "_").replace("\n", "_")
            disp += f'; filename="{safe}"'
        chunks.append(f"--{boundary}\r\nContent-Disposition: {disp}\r\nContent-Type: {ctype}\r\n\r\n".encode())
        chunks.append(payload)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


# ---------------------------------------------------------------- device sign-in (RFC 8628)

def _open_browser(url: str) -> bool:
    try:
        return bool(webbrowser.open(url))
    except webbrowser.Error:
        return False


def login(site: str, *, open_browser: bool = True, out=print) -> dict:
    """Run the device flow against ``site``. Returns the record to store. Raises UploadError."""
    status, dev = _call("POST", f"{site}/api/cli/device", body=_json({"client": CLIENT_ID}),
                        content_type="application/json")
    if status == 429:
        raise UploadError("too many sign-in attempts; wait a few minutes and try again")
    if status != 201:
        raise UploadError(_error_text(status, dev))
    try:
        device_code = str(dev["deviceCode"])
        user_code = str(dev["userCode"])
        url = str(dev["verificationUriComplete"])
    except KeyError:
        raise UploadError("the site sent an incomplete sign-in response") from None
    interval = int(dev.get("interval") or 5)
    deadline = time.monotonic() + int(dev.get("expiresIn") or 600)

    out(f"Open {url} and confirm code {user_code}")
    if open_browser and _open_browser(url):
        out("Opened your browser to sign in.")
    out("Waiting for approval on the site...")

    while True:
        time.sleep(interval)
        status, body = _call("POST", f"{site}/api/cli/token", body=_json({"deviceCode": device_code}),
                             content_type="application/json")
        token = body.get("accessToken")
        if status == 200 and isinstance(token, str) and token:
            return {"token": token, "login": str(body.get("login") or ""),
                    "expiresAt": body.get("expiresAt"), "site": site}
        err = body.get("error")
        if err == "slow_down":
            interval += 5
        elif err != "authorization_pending":
            raise UploadError(_LOGIN_FAILURES.get(err) or f"sign-in failed: {_error_text(status, body)}")
        if time.monotonic() >= deadline:
            raise UploadError("the sign-in code expired before it was approved; run `soarshelf login` again")


# ---------------------------------------------------------------- commands (return exit codes)

def _fail(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)


def _read_meta(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise UploadError(f"{path} is not UTF-8 text") from None
    except OSError as exc:
        raise UploadError(f"cannot read {path}: {exc.strerror or exc}") from None
    if path.suffix.lower() in (".yaml", ".yml"):
        # The listing's own meta.yaml: the same file `soarshelf check --meta` reads.
        import yaml

        from .submission import form_from_meta
        try:
            loaded = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise UploadError(f"{path} is not valid YAML: {exc}") from None
        if not isinstance(loaded, dict):
            raise UploadError(f"{path} must hold a mapping, not a {type(loaded).__name__}")
        return form_from_meta(loaded)
    try:
        form = json.loads(text)
    except ValueError:
        raise UploadError(f"{path} is not valid JSON") from None
    if not isinstance(form, dict):
        raise UploadError(f"{path} must hold a JSON object (the submission form), not a {type(form).__name__}")
    return form


def run_login(site_arg: str | None, *, open_browser: bool = True) -> int:
    try:
        record = login(resolve_site(site_arg), open_browser=open_browser)
        where = save_token(record)
    except UploadError as exc:
        _fail(str(exc))
        return 1
    print(f"Signed in as {record['login'] or 'unknown user'}. Token stored in {where}.")
    return 0


def run_whoami(site_arg: str | None) -> int:
    try:
        base = resolve_site(site_arg)
        creds = load_token(base)
        if creds is None:
            raise UploadError("not signed in; run `soarshelf login`")
        status, data = _call("GET", f"{base}/api/cli/whoami", token=creds.token)
    except UploadError as exc:
        _fail(str(exc))
        return 1
    if status == 401:
        _fail(_SIGNED_OUT)
        return 1
    if status != 200:
        _fail(_error_text(status, data))
        return 1
    print(f"Signed in as {data.get('login')}")
    print(f"Trust: {data.get('trust')}")
    if data.get("canUpload"):
        print("Uploads: allowed")
    else:
        print(f"Uploads: not allowed ({data.get('reason') or 'no reason given'})")
    print(f"Uploads today: {data.get('uploadsToday')} of {data.get('dailyLimit')}")
    print(f"Token expires: {data.get('expiresAt')}")
    return 0


def run_logout(site_arg: str | None) -> int:
    try:
        base = resolve_site(site_arg)
        creds = load_token(base)
    except UploadError as exc:
        _fail(str(exc))
        return 1
    if creds is None:
        print("Not signed in; nothing to remove.")
        return 0
    try:
        status, _ = _call("POST", f"{base}/api/cli/logout", token=creds.token)
    except UploadError:
        status = None
    if status == 200:
        print("Token revoked on the site.")
    elif status == 401:
        print("The token was already invalid on the site.")
    else:
        print(f"warning: could not revoke the token on the site; it stays valid until revoked at {base}/cli",
              file=sys.stderr)
    if creds.stored:
        delete_token(base)
        print("Signed out on this machine.")
    else:
        print("SOARSHELF_TOKEN is set in this environment; unset it to stop using that token.")
    return 0


ITEM_DIRS = ("connectors", "widgets", "playbooks", "solution-packs")
RAW_CONTENT = "https://raw.githubusercontent.com/ftnt-dspille/soarshelf/main/content"


def _bump(v: str) -> str:
    parts = (str(v or "1.0.0").split(".") + ["0", "0"])[:3]
    try:
        return f"{int(parts[0])}.{int(parts[1])}.{int(parts[2]) + 1}"
    except ValueError:
        return "1.0.1"


def _package_version(file: Path) -> str | None:
    """The version inside a connector or widget .tgz (its info.json), if there is one."""
    import json
    import tarfile
    if not file.name.lower().endswith((".tgz", ".tar.gz")):
        return None
    try:
        with tarfile.open(file) as t:
            for m in t.getmembers():
                if m.isfile() and m.name.count("/") <= 1 and m.name.endswith("info.json"):
                    f = t.extractfile(m)
                    return str(json.load(f).get("version") or "") or None if f else None
    except (tarfile.TarError, OSError, ValueError):
        return None
    return None


def meta_from_item(item: str, file: Path, version: str | None, changes: str | None) -> dict:
    """The submission form for an update of an item already on the site: its listing text as it stands,
    a new version and a changelog line."""
    import urllib.error
    import urllib.request

    import yaml

    current = None
    for d in ITEM_DIRS:
        try:
            with urllib.request.urlopen(f"{RAW_CONTENT}/{d}/{item}/meta.yaml", timeout=20) as r:
                current = yaml.safe_load(r.read().decode()) or {}
                break
        except urllib.error.HTTPError:
            continue
        except OSError as exc:
            raise UploadError(f"cannot read item {item}: {exc}") from None
    if current is None:
        raise UploadError(f"no item '{item}' on soarshelf (looked in {', '.join(ITEM_DIRS)})")
    new_version = version or _package_version(file) or _bump(str(current.get("version") or "1.0.0"))
    e = current.get("enhances") or None
    return {
        "title": current.get("title", ""),
        "summary": current.get("summary", ""),
        "description": current.get("description", "") or current.get("summary", ""),
        "useCases": (current.get("use_cases") or [])[:3],
        "tags": (current.get("tags") or [])[:8],
        "version": new_version,
        "changes": (changes or f"Version {new_version}.")[:500],
        "minVersion": current.get("min_version"),
        "source": current.get("source"),
        "enhances": ({"connector": e.get("connector"), "version": str(e.get("version") or ""),
                      "changes": e.get("changes") or ""} if e else None),
        "rightsConfirmed": True,
    }


def run_submit(file: Path, meta: Path | None, site_arg: str | None, *, item: str | None = None,
               version: str | None = None, changes: str | None = None) -> int:
    try:
        base = resolve_site(site_arg)
        creds = load_token(base)
        if creds is None:
            raise UploadError("not signed in; run `soarshelf login`")
        if meta is not None:
            form = _read_meta(meta)
        elif item:
            form = meta_from_item(item, file, version, changes)
        else:
            raise UploadError("give --item <slug> (update an item) or --meta <form.json> (a new item)")
        try:
            payload = file.read_bytes()
        except OSError as exc:
            raise UploadError(f"cannot read {file}: {exc.strerror or exc}") from None
        low = file.name.lower()
        ctype = ("application/zip" if low.endswith(".zip") else "application/gzip"
                 if low.endswith((".tgz", ".tar.gz")) else "application/json")
        body, content_type = _multipart([
            ("file", file.name, ctype, payload),
            ("meta", None, "application/json", _json(form)),
        ])
        status, data = _call("POST", f"{base}/api/submissions", token=creds.token, body=body,
                             content_type=content_type)
    except UploadError as exc:
        _fail(str(exc))
        return 1
    sid = data.get("id")
    if status == 201 and isinstance(sid, str):
        print(f"Submitted: {sid}")
        print(f"Status page: {base}/me/{sid}")
        return 0
    if status == 401:
        _fail(_SIGNED_OUT)
        return 1
    message = _error_text(status, data)
    if status == 409 and isinstance(sid, str):
        message += f" (existing submission: {base}/me/{sid})"
    _fail(message)
    return 1
