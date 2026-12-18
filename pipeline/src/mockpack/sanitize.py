"""Sanitize recorded vendor traffic before it is written to a public repo.

Rules (see docs/MOCKS.md):
  * Secrets: values under secret-looking keys (access_token, client_secret, password, user_code, ...) become
    REDACTED; JWT-shaped strings and Bearer tokens are replaced in any text. Auth headers are never kept.
  * Identifiers: GUIDs (tenant, object, subscription, client ids) become stable placeholders: the same input
    always gives the same placeholder, so paths and params stay consistent across one recording. Well-known
    Microsoft application ids (Graph, Exchange, SharePoint) and the all-zero GUID are public and kept.
  * People: e-mail addresses, UPNs and display names become placeholder people (user-<hash>@example.com,
    person-<hash>). Tenant domains (*.onmicrosoft.com, *.sharepoint.com) become t<hash>.example.com.
  * Addresses: private and lab IPv4 addresses become 198.51.100.x (documentation range). Public IPs are
    kept only for public-data mocks (data_class "public", e.g. the Office 365 endpoint feed).
  * Shapes: keys, types and list shapes are kept. Only values change.
  * Extra literal terms (a local-only list) are replaced everywhere; nothing else is guessed.

`assert_clean` is the last gate: the recorder refuses to write a file that still contains a value from the
recording environment file or a token, key or lab address pattern.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import uuid
from typing import Iterable

PLACEHOLDER_NS = uuid.UUID("3f7c1a52-8d4e-4b1e-9a57-2c0e6f1d9b13")  # fixed, public, not secret

_CAPTURE_TS = re.compile(r"\b\d{4}-\d{2}-\d{2}(?=[ T]\d{2}:\d{2}:\d{2})")
_GUID = re.compile(r"\b[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\b")
_PUBLIC_GUID = re.compile(
    r"^(0{8}-0{4}-0{4}-0{4}-0{12}|[0-9a-f]{8}-0000-0000-c000-0{12}|[0-9a-f]{8}-0000-0ff1-ce00-0{12})$", re.I)
_JWT = re.compile(r"eyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}")
_FORM_SECRET = re.compile(
    r"(?i)\b((?:client_secret|client_assertion|password|passwd|access_token|refresh_token|id_token|device_code|"
    r"api[_-]?key|apikey|secret|assertion)=)([^&\s\"']+)")
_BEARER = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_TENANT_HOST = re.compile(r"\b([A-Za-z0-9-]+)\.(onmicrosoft\.com|sharepoint\.com|onedrive\.com)\b", re.I)
_IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")

SECRET_KEY = re.compile(
    r"secret|password|passwd|apikey|api_key|access_token|refresh_token|id_token|assertion|private_key|"
    r"passphrase|authorization|cookie|device_code|user_code|thumbprint|credential", re.I)
PERSON_KEYS = {"displayname", "givenname", "surname", "initials", "nickname", "mailnickname", "employeeid",
               "streetaddress", "mobilephone", "businessphones", "faxnumber"}
MAIL_KEYS = {"mail", "userprincipalname", "upn", "othermails", "proxyaddresses", "username", "accountname",
             "lastloggedinusername", "signinname", "contactemail"}
REQUEST_HEADERS_KEEP = {"content-type", "accept", "accept-language", "prefer", "consistencylevel",
                        "odata-version", "odata-maxversion"}
RESPONSE_HEADERS_KEEP = {"content-type", "retry-after", "request-id", "client-request-id", "x-ms-request-id",
                         "location", "www-authenticate", "odata-version", "etag"}

CAPTURE_TIME_PLACEHOLDER = "1970-01-01T00:00:00"

LEAK_PATTERNS = [
    ("JWT", _JWT),
    ("Bearer token", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{20,}")),
    ("private key block", re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")),
    ("unredacted secret field", re.compile(r'"(client_secret|access_token|refresh_token|password)"\s*:\s*"(?!REDACTED)[^"]{6,}"')),
    ("lab address range", re.compile(r"\b10\.(?:99|100)\.\d{1,3}\.\d{1,3}\b")),
]


class LeakError(RuntimeError):
    """A recorded file still holds a secret, token, tenant id or lab address. Nothing is written."""


def _h(kind: str, value: str, n: int = 8) -> str:
    return hashlib.sha256(f"{kind}\0{value}".encode("utf-8")).hexdigest()[:n]


def _is_public_ip(ip: ipaddress._BaseAddress) -> bool:
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
                or ip.is_multicast or ip.is_unspecified)


class Sanitizer:
    def __init__(self, *, keep_public_ips: bool = False, terms: Iterable[str] = ()):
        self.keep_public_ips = keep_public_ips
        self._terms = [re.compile(re.escape(t), re.I) for t in terms if t and len(t) >= 3]

    # -- scalars -------------------------------------------------------------------------------
    def guid(self, g: str) -> str:
        if _PUBLIC_GUID.match(g):
            return g
        return str(uuid.uuid5(PLACEHOLDER_NS, g.lower()))

    def _ip(self, m: re.Match) -> str:
        text = m.group(0)
        ip = ipaddress.ip_address(text)
        if self.keep_public_ips and _is_public_ip(ip):
            return text
        return f"198.51.100.{1 + int(_h('ip', text, 4), 16) % 250}"

    def _email(self, m: re.Match) -> str:
        return f"user-{_h('mail', m.group(0).lower())}@example.com"

    def text(self, s: str) -> str:
        s = _FORM_SECRET.sub(lambda m: m.group(1) + "REDACTED", s)
        s = _CAPTURE_TS.sub("1970-01-01", s)  # capture dates are not kept in public packs
        s = _JWT.sub("REDACTED-JWT", s)
        s = _BEARER.sub("Bearer REDACTED", s)
        s = _EMAIL.sub(self._email, s)
        s = _TENANT_HOST.sub(lambda m: f"t{_h('tenant', m.group(1).lower())}.example.com", s)
        s = _GUID.sub(lambda m: self.guid(m.group(0)), s)
        s = _IPV4.sub(self._ip, s)
        for term in self._terms:
            s = term.sub("example", s)
        return s

    # -- structures ----------------------------------------------------------------------------
    def _person(self, lk: str, value: object) -> object:
        if isinstance(value, list):
            return [self._person(lk, v) for v in value]
        if not isinstance(value, str) or not value:
            return value
        if lk in MAIL_KEYS:
            return f"user-{_h('mail', value.lower())}@example.com"
        return f"person-{_h('person', value)}"

    def obj(self, value: object) -> object:
        if isinstance(value, dict):
            out = {}
            for k, v in value.items():
                key = self.text(k) if isinstance(k, str) else k
                lk = str(k).lower()
                if SECRET_KEY.search(str(k)) and v is not None:
                    out[key] = "REDACTED"
                elif lk == "innererror" and isinstance(v, dict) and "date" in v:
                    # the vendor stamps the time of the call here: that is the capture time, so it is fixed
                    out[key] = self.obj({**v, "date": CAPTURE_TIME_PLACEHOLDER})
                elif lk in PERSON_KEYS or lk in MAIL_KEYS:
                    out[key] = self._person(lk, v)
                else:
                    out[key] = self.obj(v)
            return out
        if isinstance(value, list):
            return [self.obj(v) for v in value]
        if isinstance(value, str):
            return self.text(value)
        return value

    def headers(self, headers: dict, *, response: bool = False) -> dict:
        keep = RESPONSE_HEADERS_KEEP if response else REQUEST_HEADERS_KEEP
        return {str(k).lower(): self.text(str(v)) for k, v in headers.items() if str(k).lower() in keep}


def assert_clean(text: str, forbidden: Iterable[str] = ()) -> None:
    """Raise LeakError if `text` still holds a forbidden value or a secret or lab-address pattern.

    The message names the rule that fired, never the value, so the error is safe to print.
    """
    for value in forbidden:
        if value and len(value) >= 6 and value in text:
            raise LeakError("a value from the recording environment survived sanitizing")
    for name, pattern in LEAK_PATTERNS:
        if pattern.search(text):
            raise LeakError(f"sanitizing left a {name} in the file")
    for m in _GUID.finditer(text):
        if not _PUBLIC_GUID.match(m.group(0)) and m.group(0).lower() in {v.lower() for v in forbidden if v}:
            raise LeakError("a tenant or object id survived sanitizing")
