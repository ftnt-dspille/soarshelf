"""HAR 1.2 import and export: the capture format every browser and proxy writes, round-tripped with mockpack packs.

import: each HAR entry becomes one stored exchange of one case (the case is named on the command line). Entries
export: every stored exchange of a pack becomes one HAR entry, so a pack can be opened in any HAR viewer.
Only the HAR fields mockpack uses are read or written (method, url, headers, postData, status, content).
"""

from __future__ import annotations

import base64
import json
from urllib.parse import parse_qsl, urlsplit

HAR_VERSION = "1.2"


def _headers(items: list) -> dict:
    return {str(h.get("name", "")).lower(): str(h.get("value", "")) for h in items or [] if h.get("name")}


def entries_to_exchanges(har: dict, sanitizer) -> list[dict]:
    """HAR log entries -> mockpack exchanges (sanitized with the given Sanitizer)."""
    out = []
    for entry in (har.get("log") or {}).get("entries") or []:
        req, resp = entry.get("request") or {}, entry.get("response") or {}
        url = urlsplit(req.get("url", ""))
        post = req.get("postData") or {}
        ctype = post.get("mimeType", "")
        text = post.get("text")
        body = None
        if text:
            try:
                body = json.loads(text) if "json" in ctype.lower() or text.lstrip()[:1] in "[{" else text
            except ValueError:
                body = text
        content = resp.get("content") or {}
        raw = content.get("text") or ""
        if content.get("encoding") == "base64":
            body_enc, body_out = "base64", raw
        else:
            try:
                body_out, body_enc = json.loads(raw), "json"
            except ValueError:
                body_out, body_enc = raw, "text"
        out.append({
            "auth": any(k in url.path for k in ("/oauth2/", "/devicecode", "/discovery/", "/.well-known/")),
            "request": {"method": req.get("method", "GET").upper(), "host": sanitizer.text(url.netloc),
                        "path": sanitizer.text(url.path),
                        "query": sanitizer.obj(dict(parse_qsl(url.query, keep_blank_values=True))),
                        "headers": sanitizer.headers(_headers(req.get("headers"))),
                        "body": sanitizer.obj(body) if body is not None else None},
            "response": {"status": int(resp.get("status", 0)),
                         "headers": sanitizer.headers(_headers(resp.get("headers")), response=True),
                         "body": sanitizer.obj(body_out), "body_encoding": body_enc},
        })
    return out


def exchanges_to_har(exchanges_by_case: list[tuple[str, list[dict]]], creator: str = "mockpack") -> dict:
    """Stored exchanges -> a HAR 1.2 document. `exchanges_by_case` is [(case label, exchanges)]."""
    entries = []
    for label, exchanges in exchanges_by_case:
        for ex in exchanges:
            rq, rs = ex["request"], ex["response"]
            url = f"https://{rq.get('host') or 'mock.invalid'}{rq['path']}"
            query = "&".join(f"{k}={v}" for k, v in (rq.get("query") or {}).items())
            if query:
                url += "?" + query
            req_entry = {"method": rq["method"], "url": url, "httpVersion": "HTTP/1.1", "cookies": [],
                         "headers": [{"name": k, "value": str(v)} for k, v in (rq.get("headers") or {}).items()],
                         "queryString": [{"name": k, "value": str(v)} for k, v in (rq.get("query") or {}).items()],
                         "headersSize": -1, "bodySize": -1}
            if rq.get("body") is not None:
                req_entry["postData"] = {"mimeType": "application/json",
                                         "text": json.dumps(rq["body"]) if not isinstance(rq["body"], str) else rq["body"]}
            body = rs.get("body")
            if rs.get("body_encoding") == "json":
                text, enc = json.dumps(body), None
            elif rs.get("body_encoding") == "base64":
                text, enc = body, "base64"
            else:
                text, enc = body or "", None
            content = {"size": len(text or ""), "mimeType": (rs.get("headers") or {}).get("content-type", ""),
                       "text": text}
            if enc:
                content["encoding"] = enc
            entries.append({
                "startedDateTime": "1970-01-01T00:00:00.000Z", "time": 0, "request": req_entry,
                "response": {"status": rs["status"], "statusText": "", "httpVersion": "HTTP/1.1", "cookies": [],
                             "headers": [{"name": k, "value": str(v)} for k, v in (rs.get("headers") or {}).items()],
                             "content": content, "redirectURL": "", "headersSize": -1, "bodySize": -1},
                "cache": {}, "timings": {"send": 0, "wait": 0, "receive": 0},
                "comment": label,
            })
    return {"log": {"version": HAR_VERSION, "creator": {"name": creator, "version": "1"}, "entries": entries}}
