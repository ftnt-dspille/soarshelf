"""Auth profiles: how a pack's fake service authenticates requests and issues credentials.

A pack names one profile in pack.json ("auth": {"profile": ..., "options": {...}}). The profile does three jobs:

  auth_route(...)  answers the sign-in traffic the profile owns (OAuth2 token, discovery, JWKS, device code;
                   session login). Returns None when the request is not its own.
  challenge(...)   rejects an API request with no valid credential (401). Returns None when it is valid.
  granted(...)     the roles or scopes the request's credential carries, checked against the pack's permission
                   rules; a rule the credential lacks is answered 403 naming the missing permission.

Profiles: none, oauth2 (client secret, client-certificate assertion, refresh token, device code; fake JWT access
tokens with configurable claims and roles), static-bearer, api-key (header), basic, hmac (body signature),
session-cookie (login, then cookie). Tokens are unsigned and JWT-shaped; nothing is verified cryptographically.
This is a test double, not an identity provider.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs

from .stubs import PROFILES


def _b64(raw: bytes | str) -> str:
    raw = raw.encode("utf-8") if isinstance(raw, str) else raw
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def make_jwt(claims: dict) -> str:
    header = _b64(json.dumps({"alg": "RS256", "typ": "JWT", "kid": "mockpack"}, separators=(",", ":")))
    payload = _b64(json.dumps(claims, separators=(",", ":")))
    return f"{header}.{payload}.{_b64(b'mockpack-signature')}"


def decode_claims(token: str) -> dict:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError):
        return {}


def _json(status: int, obj: object, headers: dict | None = None) -> tuple[int, dict, bytes]:
    return status, {"Content-Type": "application/json", **(headers or {})}, json.dumps(obj).encode("utf-8")


def _header(headers: dict, name: str) -> str:
    for k, v in headers.items():
        if k.lower() == name.lower():
            return str(v)
    return ""


def _bearer(headers: dict) -> str:
    value = _header(headers, "Authorization")
    return value[len("Bearer "):].strip() if value.lower().startswith("bearer ") else ""


class Profile:
    """Base profile: no checks, everything granted."""

    def __init__(self, cfg: dict | None):
        cfg = cfg or {}
        self.name = cfg.get("profile", "none")
        if self.name not in PROFILES:
            raise ValueError(f"unknown auth profile {self.name!r}; one of {PROFILES}")
        self.options = cfg.get("options") or {}

    def auth_route(self, method: str, path: str, base: str, body: bytes, headers: dict):
        return None

    def challenge(self, method: str, path: str, headers: dict, body: bytes):
        return None

    def granted(self, headers: dict) -> set[str]:
        return set(self.options.get("roles") or ["*"])


class OAuth2(Profile):
    """Client credentials (secret or certificate assertion), refresh token, device code. Fake JWT access tokens.

    Options: roles (list, "*" = all), claims (extra claims merged into every token), bad_secret (a client secret
    value refused with invalid_client), lifetime (seconds), token_suffixes, device_code_user (the user the device
    flow signs in as, informational).
    """

    DEFAULT_SUFFIXES = ("/oauth2/v2.0/token", "/oauth2/token")

    def _suffixes(self) -> tuple[str, ...]:
        return tuple(self.options.get("token_suffixes") or self.DEFAULT_SUFFIXES)

    def auth_route(self, method, path, base, body, headers):
        form = {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()} if body else {}
        if path.endswith("/.well-known/openid-configuration"):
            tenant = path.strip("/").split("/")[0] or "common"
            root = f"{base}/{tenant}"
            return _json(200, {
                "issuer": f"{root}/v2.0", "authorization_endpoint": f"{root}/oauth2/v2.0/authorize",
                "token_endpoint": f"{root}/oauth2/v2.0/token",
                "device_authorization_endpoint": f"{root}/oauth2/v2.0/devicecode",
                "jwks_uri": f"{root}/discovery/v2.0/keys", "response_types_supported": ["code"],
                "subject_types_supported": ["pairwise"], "id_token_signing_alg_values_supported": ["RS256"]})
        if path.endswith("/discovery/v2.0/keys") or path.endswith("/discovery/keys"):
            return _json(200, {"keys": [{"kty": "RSA", "use": "sig", "kid": "mockpack", "alg": "RS256",
                                         "n": _b64(b"mockpack-modulus"), "e": "AQAB"}]})
        if path.endswith("/discovery/instance"):
            return _json(200, {"tenant_discovery_endpoint": f"{base}/common/v2.0/.well-known/openid-configuration",
                               "metadata": [], "api-version": "1.1"})
        if method == "POST" and path.endswith("/oauth2/v2.0/devicecode"):
            return _json(200, {"user_code": "MOCK-CODE", "device_code": "mockpack-device-code",
                               "verification_uri": f"{base}/device", "expires_in": 900, "interval": 5,
                               "message": "Device sign-in is simulated by mockpack."})
        if method == "POST" and path.endswith(self._suffixes()):
            return self._token(path, base, form)
        return None

    def _token(self, path, base, form):
        if form.get("client_secret") and form.get("client_secret") == self.options.get("bad_secret", "MOCK-BAD-SECRET"):
            return _json(401, {"error": "invalid_client", "error_description":
                               "AADSTS7000215: Invalid client secret provided. (mockpack)", "error_codes": [7000215]})
        grant = form.get("grant_type", "client_credentials")
        if grant == "refresh_token" and not form.get("refresh_token"):
            return _json(400, {"error": "invalid_request", "error_description": "refresh_token is required"})
        if grant == "client_credentials" and form.get("client_assertion_type") and not form.get("client_assertion"):
            return _json(400, {"error": "invalid_request", "error_description": "client_assertion is required"})
        tenant = path.strip("/").split("/")[0] if "/" in path.strip("/") else "common"
        now = int(time.time())
        lifetime = int(self.options.get("lifetime", 3599))
        scope = form.get("scope", "")
        resource = scope.replace("/.default", "").strip() or base
        roles = list(self.options.get("roles") or ["*"])
        claims = {"aud": resource, "iss": f"{base}/{tenant}/v2.0", "tid": tenant,
                  "appid": form.get("client_id", "mockpack-client"), "sub": form.get("client_id", "mockpack-client"),
                  "idtyp": "app", "roles": roles, "ver": "1.0", "iat": now, "nbf": now, "exp": now + lifetime,
                  **(self.options.get("claims") or {})}
        return _json(200, {"token_type": "Bearer", "expires_in": lifetime, "ext_expires_in": lifetime,
                           "access_token": make_jwt(claims)})

    def challenge(self, method, path, headers, body):
        if not _bearer(headers):
            return _json(401, {"error": {"code": "InvalidAuthenticationToken", "message": "Access token is missing."}},
                         {"WWW-Authenticate": 'Bearer realm="mockpack"'})
        return None

    def granted(self, headers):
        return set(decode_claims(_bearer(headers)).get("roles") or [])


class StaticBearer(Profile):
    """Authorization: Bearer <token>, the token configured in options.token."""

    def challenge(self, method, path, headers, body):
        if _bearer(headers) != self.options.get("token"):
            return _json(401, {"error": {"code": "InvalidAuthenticationToken", "message": "Bearer token is not valid."}})
        return None


class ApiKey(Profile):
    """A key in a header (options.header, default Authorization), value options.key."""

    def challenge(self, method, path, headers, body):
        name = self.options.get("header", "Authorization")
        if _header(headers, name) != self.options.get("key"):
            return _json(401, {"error": {"code": "Unauthorized", "message": f"{name} key is not valid."}})
        return None


class Basic(Profile):
    """HTTP Basic with options.username and options.password."""

    def challenge(self, method, path, headers, body):
        want = "Basic " + base64.b64encode(f"{self.options.get('username', '')}:{self.options.get('password', '')}"
                                           .encode("utf-8")).decode("ascii")
        if _header(headers, "Authorization") != want:
            return _json(401, {"error": {"code": "Unauthorized", "message": "Basic credentials are not valid."}},
                         {"WWW-Authenticate": 'Basic realm="mockpack"'})
        return None


class Hmac(Profile):
    """A body signature in a header: hex HMAC-SHA256 of the body with options.secret (header X-Signature)."""

    def challenge(self, method, path, headers, body):
        name = self.options.get("header", "X-Signature")
        want = hmac.new(str(self.options.get("secret", "")).encode("utf-8"), body or b"", hashlib.sha256).hexdigest()
        if _header(headers, name) != want:
            return _json(401, {"error": {"code": "SignatureMismatch", "message": f"{name} does not match the body."}})
        return None


class SessionCookie(Profile):
    """POST options.login_path issues a session cookie; API calls need that cookie."""

    def auth_route(self, method, path, base, body, headers):
        if method == "POST" and path.endswith(self.options.get("login_path", "/login")):
            return _json(200, {"status": "ok"}, {"Set-Cookie": f"{self.options.get('cookie', 'session')}=mockpack-session; Path=/"})
        return None

    def challenge(self, method, path, headers, body):
        cookie = self.options.get("cookie", "session")
        if f"{cookie}=mockpack-session" not in _header(headers, "Cookie"):
            return _json(401, {"error": {"code": "SessionRequired", "message": "Log in first."}})
        return None


_CLASSES = {"none": Profile, "oauth2": OAuth2, "static-bearer": StaticBearer, "api-key": ApiKey,
            "basic": Basic, "hmac": Hmac, "session-cookie": SessionCookie}


def make_profile(cfg: dict | None) -> Profile:
    name = (cfg or {}).get("profile", "none")
    if name not in _CLASSES:
        raise ValueError(f"unknown auth profile {name!r}; one of {tuple(_CLASSES)}")
    return _CLASSES[name](cfg)
