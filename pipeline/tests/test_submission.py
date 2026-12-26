import json

import yaml

from soarshelf.submission import intake, slugify, to_meta

FORM = {"title": "Enrich alert source IPs!", "summary": "Looks up the source IP.", "description": "x",
        "useCases": ["enrichment"], "tags": ["ip", "BAD TAG", "virustotal"], "version": "1.2.0",
        "minVersion": None, "source": None, "rightsConfirmed": True, "author": "someone-else"}


def _content(tmp_path, maintainers=()):
    c = tmp_path / "content"
    (c / "playbooks").mkdir(parents=True)
    (c / "contributors.yaml").write_text(yaml.safe_dump({m: {"trust": "maintainer", "id": 1} for m in maintainers}))
    return c


def _pack(path, doc):
    """Minimal solution pack holding doc's first collection."""
    import zipfile
    coll = doc["data"][0]
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("pk/info.json", json.dumps({"name": "pk", "label": "Pk", "version": "1.0.0", "type": "solutionpack"}))
        zf.writestr(f"pk/playbooks/{coll['name']}/collection.metadata.json",
                    json.dumps({"name": coll["name"], "uuid": coll["uuid"]}))
        for wf in coll["workflows"]:
            zf.writestr(f"pk/playbooks/{coll['name']}/{wf['name']}.json", json.dumps({**wf, "@type": "Workflow"}))
    return path


def test_slugify():
    assert slugify("Enrich alert source IPs!") == "enrich-alert-source-ips"
    assert slugify("!!!") == "item"


def test_declared_requirements_round_trip_and_appear_in_setup(doc, meta, write_json, hub):
    from soarshelf.process import process
    from soarshelf.submission import form_from_meta
    req = [{"kind": "widget", "name": "Example widget", "source": "soarshelf",
            "url": "https://soarshelf.pages.dev/items/example"},
           {"kind": "connector", "name": "Example connector", "source": "content-hub", "url": ""}]
    converted = to_meta({**FORM, "requirements": req}, "alice")
    assert converted["requirements"] == req
    assert form_from_meta(converted)["requirements"] == req
    result = process({**meta, "requirements": req}, write_json(doc), "new", hub)
    assert [step["title"] for step in result.detail["setup"][:2]] == ["Install Example widget", "Install Example connector"]


def test_to_meta_uses_authenticated_author_and_cleans_tags():
    m = to_meta(FORM, "alice")
    assert m["author"] == "alice" and m["tags"] == ["ip", "virustotal"] and m["license"] == "MIT"


def test_intake_writes_cleaned_item(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    res = intake(write_json(doc), FORM, "alice", content, hub)
    assert res.decision == "review" and res.slug == "enrich-alert-source-ips"
    item = content / "playbooks" / res.slug
    meta = yaml.safe_load((item / "meta.yaml").read_text())
    assert meta["author"] == "alice"
    stored = json.loads((item / "playbook.json").read_text())
    assert stored["data"][0]["workflows"][0]["isActive"] is False      # cleaned, not raw
    # a different playbook with the same title gets a fresh slug
    other = json.loads(json.dumps(doc))
    wf = other["data"][0]["workflows"][0]
    wf["uuid"] = "77777777-7777-4777-8777-777777777777"
    for st in wf["steps"]:
        st["name"] += " v2"
    assert intake(write_json(other), FORM, "alice", content, hub).slug == "enrich-alert-source-ips-2"


def test_reject_writes_nothing_and_strikes(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    doc["data"][0]["workflows"][0]["steps"][1]["arguments"]["params"]["apikey"] = "0123456789abcdefLIVE"
    res = intake(write_json(doc), FORM, "alice", content, hub)
    assert res.decision == "reject" and res.strike and res.written is None
    assert not any((content / "playbooks").iterdir())


def test_rights_required(tmp_path, doc, hub, write_json):
    res = intake(write_json(doc), {**FORM, "rightsConfirmed": False}, "alice", _content(tmp_path), hub)
    assert res.decision == "reject"


def test_pr_body_neutralises_user_text():
    from soarshelf.submission import pr_body
    body = pr_body({"decision": "review", "reasons": ["Contains steps that run code"],
                    "checks": [{"severity": "warn", "title": "Email address", "location": "PB › @everyone [x](http://evil)"}]},
                   "alice", "a" * 32)
    assert "@\u200beveryone" in body and "](http" not in body and "Needs review" in body


def test_reupload_of_published_item_is_rejected(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    first = intake(write_json(doc), FORM, "alice", content, hub)
    assert first.written
    again = intake(write_json(doc), {**FORM, "title": "Totally new name"}, "mallory", content, hub)
    assert again.decision == "reject" and not again.strike
    assert any(c["id"] == "provenance.duplicate-item" and "another contributor" in c["detail"] for c in again.checks)
    # renamed steps but same uuids still match; same structure with fresh uuids too
    doc2 = json.loads(json.dumps(doc))
    doc2["data"][0]["workflows"][0]["uuid"] = "99999999-9999-4999-8999-999999999999"
    assert intake(write_json(doc2), {**FORM, "title": "Another"}, "mallory", content, hub).decision == "reject"


def test_trust_needs_matching_github_id(tmp_path, doc, hub, write_json):
    content = _content(tmp_path, maintainers=("boss",))
    real = intake(write_json(doc), FORM, "boss", content, hub, author_id=1)
    assert yaml.safe_load((real.written / "meta.yaml").read_text())["author_id"] == 1
    # same login, different account (renamed and re-registered): treated as new
    from soarshelf.build import load_trust, tier_for
    table = load_trust(content)
    assert tier_for(table, "boss", 1) == "maintainer" and tier_for(table, "boss", 999) == "new"


def test_duplicate_found_inside_published_pack(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    item = content / "solution-packs" / "some-pack"
    item.mkdir(parents=True)
    (item / "meta.yaml").write_text(yaml.safe_dump({"author": "alice"}))
    _pack(item / "pack.zip", doc)
    res = intake(write_json(doc), FORM, "mallory", content, hub, author_id=666)
    assert res.decision == "reject"
    assert any(c["id"] == "provenance.duplicate-item" and "some-pack" in c["detail"] for c in res.checks)


def test_pack_upload_holding_someone_elses_playbook_is_rejected(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    assert intake(write_json(doc), FORM, "alice", content, hub, author_id=2).written
    res = intake(_pack(tmp_path / "up.zip", doc), {**FORM, "title": "My pack"}, "mallory", content, hub, author_id=3)
    assert res.decision == "reject" and not res.strike
    assert any(c["id"] == "provenance.duplicate-item" and "another contributor" in c["detail"] for c in res.checks)


def _changed(doc):
    """The same playbook (same uuid), edited."""
    d = json.loads(json.dumps(doc))
    d["data"][0]["workflows"][0]["steps"][0]["name"] += " (edited)"
    return d


def test_new_version_of_own_item_updates_it_in_place(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    first = intake(write_json(doc), FORM, "alice", content, hub, author_id=2)
    before = yaml.safe_load((first.written / "meta.yaml").read_text())
    form = {**FORM, "title": "A brand new title", "description": "", "version": "1.3.0", "changes": "Handles IPv6."}
    res = intake(write_json(_changed(doc)), form, "Alice", content, hub, author_id=2)
    assert res.update and res.previous_version == "1.2.0" and res.slug == first.slug
    assert res.to_dict()["update"] is True
    assert [p.name for p in (content / "playbooks").iterdir()] == [first.slug]
    meta = yaml.safe_load((res.written / "meta.yaml").read_text())
    assert meta["version"] == "1.3.0" and meta["title"] == "A brand new title"
    assert meta["description"] == before["description"] == "x"      # a blank field keeps the old value
    assert meta["published"] == before["published"] and meta["updated"]
    assert [(e["version"], e["notes"]) for e in meta["changelog"]] == [("1.3.0", "Handles IPv6."),
                                                                       ("1.2.0", "First published.")]
    stored = json.loads((res.written / "playbook.json").read_text())
    assert stored["data"][0]["workflows"][0]["steps"][0]["name"].endswith("(edited)")


def test_update_needs_a_higher_version(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    intake(write_json(doc), FORM, "alice", content, hub, author_id=2)
    for v in ("1.2.0", "1.1.9"):
        res = intake(write_json(_changed(doc)), {**FORM, "version": v}, "alice", content, hub, author_id=2)
        assert res.decision == "reject" and not res.strike and res.written is None
        assert any(c["title"] == "Version must go up" for c in res.checks)


def test_update_without_a_version_bumps_the_patch(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    intake(write_json(doc), FORM, "alice", content, hub, author_id=2)
    res = intake(write_json(_changed(doc)), {**FORM, "version": ""}, "alice", content, hub, author_id=2)
    assert res.update and yaml.safe_load((res.written / "meta.yaml").read_text())["version"] == "1.2.1"


def test_item_added_by_a_maintainer_cant_be_updated_by_upload(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    first = intake(write_json(doc), FORM, "alice", content, hub)          # no author_id recorded
    res = intake(write_json(_changed(doc)), {**FORM, "version": "2.0.0"}, "alice", content, hub, author_id=2)
    assert res.decision == "reject" and not res.strike
    assert any(c["id"] == "provenance.update" and first.slug in c["detail"] for c in res.checks)


def test_same_login_other_account_cant_update(tmp_path, doc, hub, write_json):
    content = _content(tmp_path)
    intake(write_json(doc), FORM, "alice", content, hub, author_id=2)
    res = intake(write_json(_changed(doc)), {**FORM, "version": "2.0.0"}, "alice", content, hub, author_id=99)
    assert res.decision == "reject" and not res.update


def test_inert_breaks_links():
    from soarshelf.submission import _inert
    for raw in ["see https://evil.example/x", "www.evil.example", "evil.example", "mail bob@evil.example",
                "![x](javascript:alert(1))", "fixes #12", "&#64;everyone", "evil&#46;example"]:
        out = _inert(raw)
        for bad in ["://", "www.", "evil.example", "@evil", "](", "#12"]:
            assert bad not in out, (raw, out)


def test_pr_body_marks_updates():
    from soarshelf.submission import pr_body
    body = pr_body({"decision": "review", "update": True, "previousVersion": "1.2.0", "version": "1.3.0",
                    "changes": "see https://evil.example"}, "alice", "a" * 32)
    assert "**Update**" in body and "1​.​2​.​0" in body and "evil.example" not in body


def test_pack_declares_hub_connectors_for_automatic_install(tmp_path, doc, hub):
    import io
    import zipfile
    from soarshelf.process import process
    meta = {"slug": "pk", "title": "A pack", "summary": "Does pack things.", "use_cases": ["enrichment"], "author": "a"}
    res = process(meta, _pack(tmp_path / "up.zip", doc), "new", hub)
    zf = zipfile.ZipFile(io.BytesIO(res.download))
    info = json.loads(zf.read("pk/info.json"))
    data = json.loads(zf.read("pk/connectors/data.json"))
    assert {"name": "VirusTotal", "apiName": "virustotal"} in info["contents"]["connectors"]
    assert [d["install_mode"] for d in data if d["name"] == "virustotal"] == ["rpm"]
    assert not any(c["id"] == "pack.connectors.external_requirement" and "virustotal" in c["title"]
                   for c in res.detail["checks"])
    kinds = [s["kind"] for s in res.detail["setup"]]
    titles = [s["title"] for s in res.detail["setup"]]
    assert "Install the VirusTotal connector" not in titles
    assert kinds.index("import") < kinds.index("configure-connector")
    assert "VirusTotal" in next(s["detail"] for s in res.detail["setup"] if s["kind"] == "import")


def test_to_meta_maps_solution_packs_and_official_fork():
    from soarshelf.submission import to_meta

    form = {**FORM, "solutionPacks": [{"name": " Splunk Pack ", "minVersion": "7.4.0"}, {"name": "bare"}, {"name": " "}],
            "officialFork": [{"playbook": "My copy", "of": "Official", "reason": "Adds a retry."}, {}]}
    meta = to_meta(form, "alice")
    assert meta["solution_packs"] == [{"name": "Splunk Pack", "min_version": "7.4.0"}, {"name": "bare"}]
    assert meta["official_fork"] == [{"playbook": "My copy", "of": "Official", "reason": "Adds a retry."}]
    # absent when not declared, so existing items' meta.yaml does not change
    plain = to_meta(FORM, "alice")
    assert "solution_packs" not in plain and "official_fork" not in plain


def test_update_keeps_icon_and_pictures_when_new_package_has_none(tmp_path):
    from soarshelf.submission import _kept_on_update
    item = tmp_path / "ztpf-group-timer"
    (item / "package" / "ztpGroupTimer" / "images").mkdir(parents=True)
    (item / "icon.svg").write_text("<svg/>")
    (item / "package" / "ztpGroupTimer" / "images" / "01-overview.png").write_bytes(b"png")
    new = {"ztpGroupTimer-1.0.7/info.json": b"{}", "ztpGroupTimer-1.0.7/view.html": b""}
    kept = _kept_on_update(item, new)
    assert kept == {"icon.svg": b"<svg/>", "package/ztpGroupTimer-1.0.7/images/01-overview.png": b"png"}


def test_update_with_its_own_pictures_replaces_the_old_ones(tmp_path):
    from soarshelf.submission import _kept_on_update
    item = tmp_path / "w"
    (item / "package" / "w" / "images").mkdir(parents=True)
    (item / "package" / "w" / "images" / "old.png").write_bytes(b"old")
    kept = _kept_on_update(item, {"w-1.0.1/images/new.png": b"new", "w-1.0.1/info.json": b"{}"})
    assert kept == {}


def test_update_keeps_recordings_and_docs_a_release_package_leaves_out(tmp_path):
    from soarshelf.submission import _kept_on_update
    item = tmp_path / "exo"
    files = {"package/exo/tests/mockpack/mappings/get--ok-normal--00.json": b"recorded",
             "package/exo/tests/mockpack/pack.json": b"{}",
             "package/exo/docs/permissions.md": b"# Permissions",
             "tests/mockpack/pwsh/cases/get--ok-normal.json": b"recorded",
             "evidence/01-run.png": b"png"}
    for rel, raw in {**files, "package/exo/operations.py": b"old"}.items():
        (item / rel).parent.mkdir(parents=True, exist_ok=True)
        (item / rel).write_bytes(raw)
    assert _kept_on_update(item, {"exo/info.json": b"{}", "exo/operations.py": b"new"}) == files
    # An upload that brings its own recordings or docs replaces the old ones.
    own = {"exo/info.json": b"{}", "exo/tests/mockpack/pack.json": b"{}", "exo/docs/permissions.md": b"new"}
    assert not any(rel.startswith("package/") for rel in _kept_on_update(item, own))


def test_form_from_meta_round_trips_the_form_fields():
    from soarshelf.submission import form_from_meta
    meta = {"title": "A pack", "summary": "Does a thing well.", "description": "d", "version": 1.0,
            "min_version": "8.0.0", "use_cases": ["containment"], "tags": ["a-tag"],
            "official_fork": [{"playbook": "p", "of": "q", "reason": "r"}], "published": "2026-12-17"}
    form = form_from_meta(meta)
    assert form["useCases"] == ["containment"] and form["minVersion"] == "8.0.0"
    assert form["officialFork"][0]["of"] == "q" and form["rightsConfirmed"] is True
    again = to_meta(form, "alice")
    assert again["use_cases"] == meta["use_cases"] and again["official_fork"] == meta["official_fork"]


def test_submit_reads_a_meta_yaml(tmp_path):
    from soarshelf.upload_client import _read_meta
    p = tmp_path / "meta.yaml"
    p.write_text(yaml.safe_dump({"title": "A pack", "summary": "Does a thing well.", "use_cases": ["utility"],
                                 "min_version": "8.0.0", "official_fork": [{"playbook": "p", "of": "q"}]}))
    form = _read_meta(p)
    assert form["useCases"] == ["utility"] and form["officialFork"] and form["rightsConfirmed"] is True


def test_check_content_reports_what_the_site_would(tmp_path, doc, hub, write_json, capsys):
    """`check --content` is the real intake on a scratch copy: a playbook already published is a reject, nothing is written."""
    import argparse

    from soarshelf import cli
    content = _content(tmp_path)
    src = write_json(doc)
    first = intake(src, {**FORM, "rightsConfirmed": True}, "alice", content, hub, author_id=7)
    assert first.decision != "reject"
    before = sorted(p.as_posix() for p in content.rglob("*"))
    meta = tmp_path / "meta.yaml"
    meta.write_text(yaml.safe_dump({"title": "Another listing", "summary": "Same playbook again.",
                                    "use_cases": ["utility"], "author": "mallory", "author_id": 9}))
    args = argparse.Namespace(file=src, meta=meta, trust="new", json=False, clean_out=None,
                              content=content, author=None, author_id=None)
    rc = cli._check(args)
    out = capsys.readouterr().out
    assert rc == 1 and "Already published" in out and "REJECT" in out
    assert sorted(p.as_posix() for p in content.rglob("*")) == before   # the real content is untouched
