"""What a solution pack puts on a box, read from its info.json and content folders.

The Playbooks tab shows the automation. This is the rest: the modules and fields it adds, the roles it
ships, the global variables it expects you to set, and anything else its ``info.json`` lists under
``contents``. It is a summary for a person deciding whether to install the pack, built only from files
the pack already carries (the pipeline has sanitized them), so it holds no secrets by construction.
Global variable values are shown only as the pack's own default, and a name that looks like a credential
shows no value at all.
"""
from __future__ import annotations

import json
import posixpath
import re
from typing import Any

from . import config

_SECRET_NAME = re.compile(r"pass(word)?|secret|token|api[_-]?key|credential|private", re.I)
# What a field is, in a person's words, by FortiSOAR form type (falling back to the storage type).
_KIND = {
    "text": "Text", "richtext": "Rich text", "textarea": "Long text", "picklist": "Picklist", "lookup": "Lookup",
    "manyToMany": "Many-to-many link", "oneToMany": "One-to-many link", "checkbox": "Checkbox",
    "object": "JSON", "json": "JSON", "datetime": "Date and time", "date": "Date", "integer": "Number",
    "decimal": "Decimal", "ipv4": "IP address", "ipv6": "IP address", "email": "Email", "url": "URL",
    "phone": "Phone", "file": "File", "domain": "Domain", "filehash": "File hash", "multiselectpicklist": "Multi-select picklist",
}
# info.json `contents` keys already shown in their own way (or on other tabs).
_OWN = {"modules", "viewTemplates", "roles", "globalVariables", "playbooks", "connectors"}
_LABELS = {"picklists": "Picklists", "widgets": "Widgets", "dashboards": "Dashboards", "reports": "Reports",
           "schedules": "Schedules", "navigation": "Navigation", "rules": "Rules", "teams": "Teams",
           "appliances": "Appliances", "agents": "Agents"}


def _json(members: dict[str, bytes], name: str) -> Any:
    raw = members.get(name)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return None


def _root(members: dict[str, bytes]) -> str | None:
    for m in members:
        if posixpath.basename(m) == "info.json" and m.count("/") <= 1:
            return m[: -len("info.json")]
    return None


def _title(attr: dict[str, Any]) -> str:
    d = attr.get("descriptions")
    return str((d.get("singular") if isinstance(d, dict) else None) or attr.get("title") or attr.get("name") or "")


def _picklist(attr: dict[str, Any]) -> str | None:
    q = (attr.get("dataSource") or {}).get("query") if isinstance(attr.get("dataSource"), dict) else None
    for f in (q or {}).get("filters") or []:
        if isinstance(f, dict) and str(f.get("field", "")).startswith("listName"):
            return str(f.get("value") or "") or None
    return None


def _module(api: str, mmd: dict[str, Any]) -> dict[str, Any]:
    unique: set[str] = set()
    for c in mmd.get("uniqueConstraint") or []:
        for spec in c.values() if isinstance(c, dict) else []:
            unique.update(str(x) for x in (spec.get("columns") or []) if isinstance(spec, dict))
    d = mmd.get("descriptions") if isinstance(mmd.get("descriptions"), dict) else {}
    fields = []
    for a in mmd.get("attributes") or []:
        if not isinstance(a, dict) or not a.get("name"):
            continue
        ds = a.get("dataSource") if isinstance(a.get("dataSource"), dict) else {}
        form = str(a.get("formType") or a.get("type") or "")
        link = str(ds.get("model") or "") if form in ("lookup", "manyToMany", "oneToMany") else ""
        fields.append({
            "name": str(a["name"]), "title": _title(a), "kind": _KIND.get(form, form or "Text"),
            "picklist": _picklist(a) if form in ("picklist", "multiselectpicklist") else None,
            "links": link or None,
            "unique": str(a["name"]) in unique,
            "required": bool((a.get("validation") or {}).get("required")),
        })
    return {"apiName": api, "name": str(d.get("plural") or d.get("singular") or api), "stock": api in config.CORE_MODULES,
            "unique": sorted(unique), "fields": fields}


def _role(doc: dict[str, Any]) -> dict[str, Any]:
    perms = []
    for p in doc.get("modulePermissions") or []:
        if isinstance(p, dict):
            perms.append({"module": str(p.get("module") or ""), "create": bool(p.get("canCreate")),
                          "read": bool(p.get("canRead")), "update": bool(p.get("canUpdate")),
                          "delete": bool(p.get("canDelete")), "execute": bool(p.get("canExecute"))})
    return {"name": str(doc.get("name") or ""), "description": str(doc.get("description") or "")[:400], "permissions": perms}


def summarize(members: dict[str, bytes]) -> dict[str, Any] | None:
    """The pack's contents as the Contents tab shows them, or None when the file is not a readable pack."""
    root = _root(members)
    info = _json(members, f"{root}info.json") if root is not None else None
    if not isinstance(info, dict):
        return None
    contents = info.get("contents") if isinstance(info.get("contents"), dict) else {}

    modules = []
    for name in sorted(members):
        if name.startswith(f"{root}modules/") and name.endswith("/mmd.json"):
            mmd = _json(members, name)
            if isinstance(mmd, dict):
                modules.append(_module(name[len(f"{root}modules/"):-len("/mmd.json")], mmd))

    roles = []
    for name in sorted(members):
        if name.startswith(f"{root}roles/"):
            doc = _json(members, name)
            if isinstance(doc, dict) and doc.get("name"):
                roles.append(_role(doc))

    variables = []
    for v in _json(members, f"{root}playbooks/globalVariables.json") or []:
        if isinstance(v, dict) and v.get("name"):
            name = str(v["name"])
            default = "" if _SECRET_NAME.search(name) else str(v.get("default_value", v.get("value")) or "")[:160]
            variables.append({"name": name, "default": default})

    others = []
    for key, val in contents.items():
        if key in _OWN or not isinstance(val, (list, dict)) or not val:
            continue
        names = [str((e.get("name") or e.get("apiName") or "")) if isinstance(e, dict) else str(e)
                 for e in (val if isinstance(val, list) else val.values())]
        others.append({"kind": _LABELS.get(key, key), "names": [n for n in names if n][:30], "count": len(val)})

    out: dict[str, Any] = {
        "modules": modules, "roles": roles, "globalVariables": variables,
        "recordTags": [str(t) for t in info.get("recordTags") or []][:20],
        "others": others,
        "publisher": str(info.get("publisher") or ""),
    }
    return out if any(out[k] for k in ("modules", "roles", "globalVariables", "recordTags", "others")) else None
