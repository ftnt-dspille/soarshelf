"""Test an item's download on a live FortiSOAR and record the result in its meta.yaml.

What it does, for playbooks and solution packs:

1. Builds the item exactly as the site does, so the file tested is the file people
   download.
2. Gives every collection, playbook, step, route and group a fresh UUID and prefixes
   each collection name, so the copy can't collide with or overwrite anything already
   on the box (much of this content came from our own boxes).
3. Imports it and checks every playbook and step arrived.
4. Optionally runs named playbooks to completion. Only playbooks with a manual or
   referenced trigger are switched on in the copy; record, schedule and API
   triggers stay off so nothing fires on its own.
5. Deletes the copy (``--keep`` leaves it for a look in the UI).

The box comes from the pyfsr instance registry, so no host or credential is
written anywhere in this repo. ``--record`` merges the result into the ``tested`` entry in meta.yaml
naming only the platform version.
"""
from __future__ import annotations

import io
import json
import posixpath
import re
import tarfile
import time
import uuid as uuidlib
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

from . import config

PREFIX = "soarshelf-verify · "
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
# Triggers that never fire on their own: safe to switch on in a scratch copy.
SAFE_TRIGGERS = {"Manual trigger", "Referenced"}


class VerifyError(Exception):
    pass


def collections_from_download(kind: str, body: bytes) -> list[dict[str, Any]]:
    """The playbook collections inside a download, as import-ready collection objects."""
    if kind == "playbook":
        doc = json.loads(body)
        return [c for c in doc.get("data") or [] if isinstance(c, dict)]
    if kind == "solution-pack":
        z = zipfile.ZipFile(io.BytesIO(body))
        meta: dict[str, dict[str, Any]] = {}
        pbs: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for n in sorted(z.namelist()):
            parts = n.split("/")
            if "playbooks" not in parts or not n.endswith(".json"):
                continue
            folder = posixpath.dirname(n)
            if posixpath.basename(folder) == "playbooks":
                continue  # pack-level files such as tags.json, not a collection
            if posixpath.basename(n) == "collection.metadata.json":
                meta[folder] = json.loads(z.read(n))
            else:
                pbs[folder].append(json.loads(z.read(n)))
        return [{**meta.get(f, {"name": posixpath.basename(f)}), "workflows": w} for f, w in pbs.items()]
    if kind in ("connector", "widget"):
        # A connector/widget tgz carries its sample playbook collections under
        # <pkg>/playbooks/*.json as regular export docs. Members are only read,
        # never extracted, so archive paths can't escape anywhere.
        out: list[dict[str, Any]] = []
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:*") as z:
            for n in sorted(z.getnames()):
                if "playbooks" in n.split("/") and n.endswith(".json"):
                    doc = json.load(z.extractfile(n))
                    out += [c for c in doc.get("data") or [] if isinstance(c, dict)]
        if not out:
            raise VerifyError(f"the {kind} package ships no playbook collections to test")
        return out
    raise VerifyError(f"live testing covers playbooks, solution packs and connectors, not {kind}s")


def _defined_uuids(collections: list[dict[str, Any]]) -> set[str]:
    """UUIDs the export itself defines. Anything else (step types, picklists,
    connectors) belongs to the platform and must keep its value."""
    out: set[str] = set()
    for c in collections:
        out.add(str(c.get("uuid") or ""))
        for w in c.get("workflows") or []:
            out.add(str(w.get("uuid") or ""))
            for key in ("steps", "routes", "groups"):
                for o in w.get(key) or []:
                    if isinstance(o, dict):
                        out.add(str(o.get("uuid") or ""))
    return {u for u in out if UUID_RE.fullmatch(u)}


def scratch_copy(collections: list[dict[str, Any]], run: set[str]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Fresh UUIDs everywhere, prefixed names, and only safe triggers switched on.
    Returns the copy and {playbook name: new uuid}."""
    copy = json.loads(_remap(json.dumps(collections), _defined_uuids(collections)))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    names: dict[str, str] = {}
    for c in copy:
        # A deleted scratch collection lives on in the recycle bin, and its name
        # still holds the uniqueness constraint -- so stamp every run's copy.
        c["name"] = f"{PREFIX}{stamp} {str(c.get('name') or 'collection')}"
        c.pop("id", None)
        c.pop("@id", None)
        for w in c.get("workflows") or []:
            names[w["name"]] = w["uuid"]
            w["isActive"] = w["name"] in run or _trigger(w) == "Referenced"
            if w["isActive"] and _trigger(w) not in SAFE_TRIGGERS:
                raise VerifyError(f"{w['name']!r} has a {_trigger(w)} trigger; only manual or "
                                  "referenced playbooks are run on a shared box")
    missing = run - names.keys()
    if missing:
        raise VerifyError(f"no playbook named {', '.join(sorted(missing))}")
    return copy, names


HARNESS = "soarshelf-verify call: "


def harness(target: str, target_uuid: str, args: dict[str, Any], module: str | None = None) -> dict[str, Any]:
    """A throwaway manual playbook that calls ``target`` with ``args``, the way a parent
    playbook would. Referenced playbooks only get ``vars.input.params`` from a caller,
    so running one directly would test it with empty inputs. With ``module`` the caller
    starts from a record of that module and passes it on as ``vars.input.records``.

    Compiled with the fsr_playbooks CLI (``fsrpb``, or $FSRPB), a test-only tool."""
    import os
    import shutil
    import subprocess
    import tempfile

    fsrpb = os.environ.get("FSRPB") or shutil.which("fsrpb")
    if not fsrpb:
        raise VerifyError("--call needs the fsr_playbooks CLI: put fsrpb on PATH or set FSRPB")
    reserved = {"name", "type", "next", "workflowReference", "apply_async", "pass_parent_env", "pass_input_record"}
    if reserved & args.keys():
        raise VerifyError(f"argument names clash with step keys: {sorted(reserved & args.keys())}")
    doc = {"collection": "soarshelf-verify harness", "playbooks": [{
        "name": HARNESS + target,
        "steps": [
            {"name": "Start", "type": "start", "next": "Call", **({"module": module} if module else {})},
            {"name": "Call", "type": "workflow_reference", "workflowReference": f"/api/3/workflows/{target_uuid}",
             **args, "apply_async": False, "pass_parent_env": False, "pass_input_record": bool(module),
             "next": "Result"},
            {"name": "Result", "type": "set_variable", "vars": {"soarshelf_result": "{{ vars.steps.Call | tojson }}"}},
        ]}]}
    with tempfile.TemporaryDirectory() as tmp:
        src, out = Path(tmp) / "h.yaml", Path(tmp) / "h.json"
        src.write_text(yaml.safe_dump(doc, sort_keys=False))
        r = subprocess.run([fsrpb, "compile", str(src), "-o", str(out)], capture_output=True, text=True)
        if r.returncode:
            raise VerifyError(f"harness didn't compile: {(r.stderr or r.stdout).strip()[-600:]}")
        (w,) = json.loads(out.read_text())["data"][0]["workflows"]
    # The compiler derives UUIDs from names; make them fresh like the rest of the copy.
    wrap = [{"workflows": [w]}]
    fresh = json.loads(_remap(json.dumps(wrap), _defined_uuids(wrap)))[0]["workflows"][0]
    fresh["isActive"] = True
    return fresh


def _remap(text: str, uuids: set[str]) -> str:
    """Give each export-defined UUID a fresh one, wherever it appears and in any case."""
    for old in {u.lower() for u in uuids}:
        text = re.sub(re.escape(old), str(uuidlib.uuid4()), text, flags=re.I)
    return text


def _trigger(w: dict[str, Any]) -> str:
    """The playbook's trigger, from the step ``triggerStep`` names. If that doesn't
    resolve, or any other trigger-type step is unsafe, it's ``Unknown`` so the
    playbook is never switched on: a step list could put a manual step first while
    the real trigger fires on record creation."""
    want = str(w.get("triggerStep") or "").rsplit("/", 1)[-1].lower()
    steps = [(str(s.get("uuid") or "").lower(), str(s.get("stepType") or "").rsplit("/", 1)[-1].lower())
             for s in w.get("steps") or [] if isinstance(s, dict)]
    uuids = [u for u, _ in steps]
    # Empty or repeated step ids make "the trigger step" ambiguous: never guess.
    if not want or "" in uuids or len(set(uuids)) != len(uuids):
        return "Unknown"
    hits = [t for u, t in steps if u == want]
    label = config.TRIGGER_LABELS.get(hits[0], "Unknown") if len(hits) == 1 else "Unknown"
    others = [config.TRIGGER_LABELS[t] for u, t in steps if t in config.TRIGGER_LABELS and u != want]
    return label if label in SAFE_TRIGGERS and all(o in SAFE_TRIGGERS for o in others) else "Unknown"


def _platform(client: Any) -> str:
    raw = client.system.version()
    v = raw.get("version") if isinstance(raw, dict) else getattr(raw, "version", raw)
    m = re.match(r"\d+\.\d+\.\d+", str(v or ""))
    if not m:
        raise VerifyError(f"could not read the platform version: {raw!r}")
    return m.group(0)


def run(item: Path, *, instance: str | None, playbooks: list[str], calls: list[str], on_record: str | None,
        inputs: dict[str, Any], expect: dict[str, str] | None = None,
        answers: dict[str, Any], timeout: float, keep: bool) -> dict[str, Any]:
    """Import (and optionally run) one item on a live box. Returns the test entry."""
    from pyfsr.instances import InstanceRegistry

    from .build import load_trust, process_item
    from .hubindex import hub_index

    res = process_item(item, load_trust(item.parent.parent), hub_index())
    if res.download is None or res.decision == "reject":
        raise VerifyError(f"{item.name} doesn't build: {'; '.join(res.reasons)}")
    kind = res.detail["type"]
    source = collections_from_download(kind, res.download)
    copy, uuids = scratch_copy(source, set(playbooks) | set(calls))
    for name in calls:
        w = next(w for c in copy for w in c["workflows"] if w["name"] == name)
        if _trigger(w) != "Referenced":
            raise VerifyError(f"--call is for referenced playbooks; use --run for {name!r}")
        # A declared input with no --inputs value reaches the playbook as blank, and the
        # run still "passes": refuse before touching the box.
        given = inputs.get(name) or {}
        unset = [p for p in (w.get("parameters") or []) if p not in given]
        if unset:
            raise VerifyError(f"{name!r} declares input(s) {unset} but --inputs gives none; "
                              "they would arrive blank")
    module, record_uuid = (on_record.split("/", 1) if on_record else (None, None))
    if on_record and not (module and UUID_RE.fullmatch(record_uuid or "")):
        raise VerifyError("--on-record takes module/uuid, e.g. alerts/<uuid>")
    harnesses = {name: harness(name, uuids[name], inputs.get(name) or {}, module) for name in calls}
    if harnesses:
        copy[0]["workflows"] += harnesses.values()

    client = _connect(InstanceRegistry.load(), instance)
    platform = _platform(client)
    print(f"{item.name} v{res.detail['version']} → FortiSOAR {platform}")
    created: list[str] = []
    try:
        for c in copy:
            got = client.workflow_collections.import_export({"type": "workflow_collections", "data": [c]})
            created += [g.uuid for g in got if getattr(g, "uuid", None)]
        for c in copy:
            want_steps = sum(len(w.get("steps") or []) for w in c["workflows"])
            want_pbs = len(c["workflows"])
            live = client.post("/api/query/workflows", data={
                "logic": "AND", "filters": [{"field": "collection.name", "operator": "eq",
                                             "value": c["name"], "type": "primitive"}]},
                params={"$limit": 1000, "$relationships": "true"})
            rows = live.get("hydra:member") or []
            got_steps = sum(len(w.get("steps") or []) for w in rows)
            print(f"  imported {c['name'][len(PREFIX):]}: {len(rows)}/{want_pbs} playbooks, "
                  f"{got_steps}/{want_steps} steps")
            if len(rows) != want_pbs or got_steps != want_steps:
                raise VerifyError("the import is missing playbooks or steps")
        ran = []
        on = {"record_uuid": record_uuid, "module": module} if module else {}
        tolerated = _tolerated_errors(copy)
        for name in playbooks:
            # Values go as top-level trigger body keys (pyfsr ``env=``): that is
            # the shape that populates ``vars.input.params.<name>`` for a start
            # step with declared ``inputVariables`` -- the UI Execute dialog's
            # shape. ``inputs=`` would land as ``vars.inputs`` and never bind.
            r = client.playbooks.run_and_wait(playbook_uuid=uuids[name], env=inputs.get(name) or None,
                                              answers=answers or None, timeout=timeout, **on)
            print(f"  ran {name}: {r.status}")
            if not r.succeeded and not _only_ignored_errors(client, r.pk, r.status, tolerated.get(name, set())):
                raise VerifyError(f"{name} ended {r.status}: {_why(client, r)}")
            if expect:
                _finish(client, r, name, "ran", expect, tolerated)
            ran.append(name)
        for name, h in harnesses.items():
            r = client.playbooks.run_and_wait(playbook_uuid=h["uuid"], answers=answers or None, timeout=timeout, **on)
            _finish(client, r, name, "called", expect or {}, tolerated)
            ran.append(name)
    finally:
        if keep:
            print(f"  kept on the box: {', '.join(c['name'] for c in copy)}")
        else:
            for u in created:
                # Only ever delete what this run made: check the scratch name first.
                if client.workflow_collections.get(u, relationships=False).name.startswith(PREFIX):
                    client.workflow_collections.delete(u, hard=True)
            print(f"  removed {len(created)} scratch collection(s)")
    return {"platform": platform, "version": res.detail["version"], "sha256": res.detail["download"]["sha256"],
            "result": "ran" if ran else "imported", "playbooks": ran}


def _tolerated_errors(copy: list[dict[str, Any]]) -> dict[str, set[str]]:
    """Per playbook, the steps whose errors the playbook itself allows (``ignore_errors``):
    the box then reports the run ``finished with error`` even when the flow took the
    branch the step was written for, e.g. a refused connector call that ends in a
    ``*_failed`` outcome."""
    out: dict[str, set[str]] = {}
    for c in copy:
        for w in c.get("workflows") or []:
            out[w["name"]] = {str(s.get("name")) for s in w.get("steps") or []
                              if isinstance(s, dict) and (s.get("arguments") or {}).get("ignore_errors")}
    return out


def _run_pk(x: Any) -> str | None:
    m = re.search(r"/(\d+)/?$", str(x.get("@id") or "")) if isinstance(x, dict) else None
    return m.group(1) if m else (str(x) if x is not None else None)


def _only_ignored_errors(client: Any, pk: Any, status: Any, ignored: set[str]) -> bool:
    """True when the run ended ``finished with error`` and every step that errored is one the
    playbook marks ``ignore_errors``. Any other failure still fails the test."""
    if status != "finished with error" or not ignored or not pk:
        return False
    steps = client.playbooks.run_env(str(pk)).steps or {}
    bad = [n for n, st in steps.items() if st.status not in ("finished", "skipped")]
    return bool(bad) and all(n in ignored for n in bad)


def _finish(client: Any, r: Any, name: str, verb: str, expect: dict[str, str],
            tolerated: dict[str, set[str]] | None = None) -> None:
    """Every run under the task finished, and `name`'s last step has the expected values.

    A caller and everything it calls share one task id, and pyfsr may hand back
    any of those runs, so each run is read from the log by playbook name."""
    runs = client.playbooks.log_list(task_id=r.task_id, limit=100).get("hydra:member") or []
    tolerated = tolerated or {}
    unfinished = [f"{x.get('name')}: {x.get('status')}" for x in runs
                  if x.get("status") != "finished"
                  and not _only_ignored_errors(client, _run_pk(x), x.get("status"), tolerated.get(x.get("name"), set()))]
    print(f"  {verb} {name}: {len(runs) - len(unfinished)}/{len(runs)} runs finished")
    if unfinished or not runs:
        raise VerifyError(f"{name}: {'; '.join(unfinished) or 'no runs logged'}; {_why(client, r)}")
    last_step, result = _final_result(client, runs, name)
    print(f"    {last_step} → {json.dumps(result, default=str)[:300]}")
    _check_expect(name, result, expect)


def _connect(registry: Any, instance: str | None, tries: int = 5) -> Any:
    """Log in, waiting out the auth service when it's briefly overloaded (it answers
    400 after many logins in a row and recovers on its own)."""
    import time

    for i in range(tries):
        try:
            return registry.client(instance)
        except Exception as exc:  # noqa: BLE001 - only login errors reach here
            if i == tries - 1 or "Authentication failed (400)" not in str(exc):
                raise
            time.sleep(20 * (i + 1))
    raise AssertionError("unreachable")


def _final_result(client: Any, runs: list[dict[str, Any]], name: str) -> tuple[str, dict[str, Any]]:
    """What ``name`` handed back: the result of its last finished step."""
    mine = [x for x in runs if x.get("name") == name]
    m = re.search(r"/(\d+)/?$", str(mine[0].get("@id") or "")) if mine else None
    if not m:
        raise VerifyError(f"no run of {name!r} in the log")
    steps = client.playbooks.run_env(m.group(1)).steps or {}
    done = [(n, st) for n, st in steps.items() if st.status == "finished" and st.end_time]
    if not done:
        return "", {}
    n, st = max(done, key=lambda d: d[1].end_time)
    return n, st.result if isinstance(st.result, dict) else {"result": st.result}


def _check_expect(name: str, got: dict[str, Any], expect: dict[str, str]) -> None:
    """Finishing isn't working: compare the playbook's final result with what it should be."""
    if not expect:
        return
    wrong = {k: got.get(k) for k, v in expect.items() if str(got.get(k)) != v}
    if wrong:
        raise VerifyError(f"{name} finished but returned {wrong}, expected "
                          f"{ {k: expect[k] for k in wrong} }")
    print(f"    as expected: {expect}")


def _why(client: Any, r: Any) -> str:
    """The failing step and its error, as far as the run log says."""
    if r.failure and (r.failure.failing_step or r.failure.error_message):
        return f"{r.failure.failing_step}: {r.failure.error_message}"[:800]
    bad = [f"{st.name}: {st.status} {st.result_preview or ''}".strip() for st in r.steps
           if st.status not in ("finished", "skipped")]
    if bad:
        return "; ".join(bad)[:800]
    try:
        f = client.playbooks.run_failure(r.pk)
        if f:
            return f"{f.failing_step}: {f.error_message}"[:800]
    except Exception:  # noqa: BLE001 - best effort; the status alone still fails the test
        pass
    return "no detail in the run log"


_RANK = {"imported": 1, "ran": 2}


def _same_test(old: Any, new: dict[str, Any]) -> bool:
    """An entry for the same platform and item version. A sha256 on both sides must agree:
    another sha256 is another payload, and its branch evidence does not carry over."""
    if not (isinstance(old, dict) and str(old.get("platform")) == new["platform"]
            and str(old.get("version")) == new["version"]):
        return False
    old_sha, new_sha = str(old.get("sha256") or ""), str(new.get("sha256") or "")
    return not (old_sha and new_sha) or old_sha == new_sha


def _merge(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """One entry from two runs of the same platform and version: the branches of both
    (identical names once), the notes of both (identical notes once), and the stronger
    result. Other keys of the older entry are kept."""
    notes = list(dict.fromkeys(n for n in (str(old.get("notes") or ""), str(new.get("notes") or "")) if n))
    playbooks = list(dict.fromkeys([*(old.get("playbooks") or []), *(new.get("playbooks") or [])]))
    result = max(old.get("result", "imported"), new.get("result", "imported"), key=lambda r: _RANK.get(r, 0))
    return {**old, **new, "sha256": old.get("sha256") or new.get("sha256"), "result": result,
            "playbooks": playbooks, "notes": " ".join(notes)}


def record(item: Path, entry: dict[str, Any], notes: str = "") -> None:
    """Merge this run into the meta.yaml ``tested`` entry for its platform and version.

    Each platform and item version keeps one entry that accumulates across runs: the
    branches and notes of every run are kept, identical ones once. The result never
    drops from ``ran`` to ``imported``. A run on the same version but a different
    payload (sha256) is recorded as its own entry."""
    f = item / "meta.yaml"
    meta = yaml.safe_load(f.read_text()) or {}
    e = {k: v for k, v in {**entry, "notes": notes}.items() if v not in ("", [], None)}
    tested = meta.get("tested") if isinstance(meta.get("tested"), list) else []
    merged: dict[str, Any] = dict(e)
    before = [t for t in tested if _same_test(t, e)]
    for old in before:
        merged = _merge(old, merged)
    keep = [t for t in tested if not any(t is b for b in before)]
    meta["tested"] = [merged] + keep
    f.write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True, width=100))
    action = "merged into" if before else "recorded"
    print(f"  {action}: {merged['result']} on {merged['platform']} ({len(merged.get('playbooks') or [])} branch(es))")
