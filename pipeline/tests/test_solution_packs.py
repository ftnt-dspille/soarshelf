"""meta.yaml ``solution_packs:`` (pack playbooks cover references), ``official_fork:``
(a narrow maintainer override of the official-copy REJECT), and the pack zip reader."""
from __future__ import annotations

import json
import zipfile

from soarshelf import deps as deps_mod
from soarshelf.checks import brand
from soarshelf.hubindex import HubIndex, pack_playbooks_from_zip, structure_key
from soarshelf.model import ParsedCollection, ParsedPlaybook, Severity, Step
from soarshelf.process import process

PACK_UUID = "466ac365-4522-4dfd-8a0d-cb7068fe9565"
PACK_NAME = "> get or create fmg policy package"
PACK = "fortiManagerZTPFlow"


def _hub(**kw) -> HubIndex:
    base = dict(
        snapshot="2026-12-01",
        connectors={},
        packs={PACK: {"label": "FortiManager ZTP Flow", "version": "1.2.0",
                      "versions": ["1.0.7", "1.2.0"]}},
        pack_playbooks={PACK: {PACK_UUID: PACK_NAME}},
    )
    base.update(kw)
    return HubIndex(**base)


def _pb(name, steps, uuid="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"):
    return ParsedPlaybook(name=name, description="", trigger_step=None, routes=[], uuid=uuid,
                          steps=[Step(id=f"s{i}", name=f"step {i}", type_uuid="t", arguments=a)
                                 for i, a in enumerate(steps)])


def _ref(uuid):
    return {"workflowReference": f"/api/3/workflows/{uuid}"}


# --- pack coverage ---------------------------------------------------------------

def test_reference_into_a_declared_pack_is_covered_not_missing():
    hub = _hub()
    covered = deps_mod.covered_playbooks([deps_mod.DeclaredPack(PACK, "1.2.0", "available", "1.2.0")], hub)
    parent = _pb("parent", [_ref(PACK_UUID)])
    deps = deps_mod.collect([ParsedCollection("c", "", [parent])], set(), None, covered)
    assert deps.missing_refs == []
    assert [(r.pack, r.playbook) for r in deps.pack_refs] == [(PACK, PACK_NAME)]
    checks = {c.id: c for c in deps_mod.checks(deps, [])}
    assert "deps.missing-reference" not in checks
    assert checks["deps.pack-playbook"].severity is Severity.INFO
    assert PACK in checks["deps.pack-playbook"].detail or PACK_NAME in checks["deps.pack-playbook"].detail


def test_same_reference_without_the_declaration_still_warns():
    parent = _pb("parent", [_ref(PACK_UUID)])
    deps = deps_mod.collect([ParsedCollection("c", "", [parent])], set(), None, {})
    assert deps.missing_refs == ["c › parent › step 0"]
    assert deps.pack_refs == []


def test_declared_pack_with_no_playbook_list_leaves_the_reference_missing():
    hub = _hub(pack_playbooks={})
    covered = deps_mod.covered_playbooks([deps_mod.DeclaredPack(PACK, None, "available", "1.2.0")], hub)
    deps = deps_mod.collect([ParsedCollection("c", "", [_pb("p", [_ref(PACK_UUID)])])], set(), None, covered)
    assert deps.missing_refs and deps.pack_refs == []


def test_declared_packs_parse_and_check_the_hub():
    hub = _hub()
    packs, checks = deps_mod.declared_packs(
        {"solution_packs": [{"name": PACK, "min_version": "1.2.0"}]}, hub)
    assert [(p.name, p.minimum, p.hub) for p in packs] == [(PACK, "1.2.0", "available")]
    assert checks == []


def test_declared_pack_not_on_the_hub_warns_and_a_newer_minimum_warns():
    hub = _hub()
    packs, checks = deps_mod.declared_packs({"solution_packs": [
        {"name": "notAPack", "min_version": "1.0.0"},
        {"name": PACK, "min_version": "2.0.0"}]}, hub)
    assert [p.hub for p in packs] == ["missing", "available"]
    ids = {c.id: c.severity for c in checks}
    assert ids == {"deps.pack-missing": Severity.WARN, "deps.pack-version": Severity.WARN}


def test_malformed_solution_packs_entry_is_a_block():
    _, checks = deps_mod.declared_packs({"solution_packs": [{"min_version": "1.0.0"}, "x"]}, _hub())
    assert checks[0].id == "meta.solution-packs" and checks[0].severity is Severity.BLOCK
    _, checks = deps_mod.declared_packs({"solution_packs": [{"name": PACK, "min_version": "latest"}]}, _hub())
    assert checks[0].severity is Severity.BLOCK
    _, checks = deps_mod.declared_packs({"solution_packs": "fortiManagerZTPFlow"}, _hub())
    assert checks[0].severity is Severity.BLOCK


def test_pack_zip_reader_takes_workflows_and_the_root_version(tmp_path):
    zp = tmp_path / "pack.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("solution-pack-x-1.2.0/info.json", json.dumps({"version": "1.2.0"}))
        z.writestr("solution-pack-x-1.2.0/playbooks/10 - SP - one.json",
                   json.dumps({"@type": "Workflow", "uuid": PACK_UUID.upper(), "name": PACK_NAME}))
        z.writestr("solution-pack-x-1.2.0/collections/c.json",
                   json.dumps({"@type": "WorkflowCollection", "uuid": "cccccccc-0000-4000-8000-000000000000"}))
        z.writestr("solution-pack-x-1.2.0/dashboards/d/info.json", json.dumps({"version": "9.9.9"}))
        z.writestr("solution-pack-x-1.2.0/playbooks/broken.json", "{not json")
    got = pack_playbooks_from_zip(zp)
    assert got == {"version": "1.2.0", "playbooks": {PACK_UUID: PACK_NAME}}


def test_shipped_ztp_flow_snapshot_covers_the_pack_playbooks():
    hub = HubIndex.load()
    names = hub.pack_playbooks.get(PACK, {})
    assert len(names) > 100
    assert hub.packs[PACK]["version"] == "1.2.0"


# --- official_fork ----------------------------------------------------------------

def test_official_fork_entries_validate():
    forks, checks = brand.official_forks({"official_fork": [
        {"playbook": "A", "of": "B", "reason": "fixes the oid typo"},
        {"playbook": "C", "of": "D", "reason": "  "},
        {"playbook": "E", "reason": "no of"},
    ]})
    assert forks == {"A": {"of": "B", "reason": "fixes the oid typo"}}
    assert [c.severity for c in checks] == [Severity.BLOCK]
    assert "C" in checks[0].detail and "E" in checks[0].detail


def test_official_fork_must_be_a_list():
    forks, checks = brand.official_forks({"official_fork": {"playbook": "A"}})
    assert forks == {} and checks[0].severity is Severity.BLOCK


def _structure_playbook(name, uuid):
    steps = [("Start", "manual"), ("Get things", "connector"), ("Save", "set_variable")]
    return ParsedPlaybook(name=name, description="", trigger_step=None, routes=[], uuid=uuid,
                          steps=[Step(id=f"s{i}", name=n, type_uuid=t, arguments={})
                                 for i, (n, t) in enumerate(steps)])


def _official_hub(steps):
    return _hub(official_structures={structure_key(steps): "fortiManagerZTPFlow-1.2.0"})


OFFICIAL_STEPS = [("Start", "manual"), ("Get things", "connector"), ("Save", "set_variable")]


def test_named_fork_is_an_info_and_others_stay_a_block():
    hub = _official_hub(OFFICIAL_STEPS)
    fork_pb = _structure_playbook("forked one", "11111111-1111-4111-8111-111111111111")
    copy_pb = _structure_playbook("unnamed copy", "22222222-2222-4222-8222-222222222222")
    colls = [ParsedCollection("c", "", [fork_pb, copy_pb])]
    forks = {"forked one": {"of": PACK_NAME, "reason": "fixes the oid typo"}}
    res = brand.provenance(colls, {}, hub, forks)
    by_id = {(r.id, r.severity): r for r in res}
    assert ("provenance.official-structure", Severity.BLOCK) in by_id
    assert by_id[("provenance.official-structure", Severity.BLOCK)].location == "c › unnamed copy"
    info = by_id[("provenance.official-fork", Severity.INFO)]
    assert "fixes the oid typo" in info.detail and info.location == "c › forked one"


def test_mixed_pack_official_matches_are_reviewed_but_mostly_copied_pack_is_blocked():
    hub = _official_hub(OFFICIAL_STEPS)
    official = _structure_playbook("copy", "11111111-1111-4111-8111-111111111111")
    own = [_structure_playbook(f"own {i}", f"22222222-2222-4222-8222-{i:012d}") for i in range(2)]
    for pb in own:
        pb.steps[1].name = f"Custom step {pb.name}"
    mixed = brand.provenance([ParsedCollection("c", "", [official, *own])], {}, hub, mixed_pack_review=True)
    assert any(r.id == "provenance.official-structure" and r.severity is Severity.WARN for r in mixed)
    copied = brand.provenance([ParsedCollection("c", "", [official, own[0]])], {}, hub, mixed_pack_review=True)
    assert any(r.id == "provenance.official-structure" and r.severity is Severity.BLOCK for r in copied)


def test_fork_naming_nothing_or_no_copy_is_a_warning():
    hub = _official_hub(OFFICIAL_STEPS)
    own = ParsedPlaybook(name="own work", description="", trigger_step=None, routes=[],
                         uuid="33333333-3333-4333-8333-333333333333",
                         steps=[Step(id=f"s{i}", name=f"own {i}", type_uuid="t", arguments={}) for i in range(4)])
    colls = [ParsedCollection("c", "", [own])]
    forks = {"own work": {"of": PACK_NAME, "reason": "y"}, "ghost": {"of": PACK_NAME, "reason": "y"}}
    res = brand.provenance(colls, {}, hub, forks)
    warns = sorted(r.location for r in res if r.severity is Severity.WARN)
    assert warns == ["ghost", "own work"]
    assert all(r.id != "provenance.official-structure" for r in res)


def test_fork_of_an_unknown_pack_playbook_warns():
    hub = _official_hub(OFFICIAL_STEPS)
    colls = [ParsedCollection("c", "", [_structure_playbook("forked", "44444444-4444-4444-8444-444444444444")])]
    res = brand.provenance(colls, {}, hub, {"forked": {"of": "No such playbook", "reason": "r"}})
    assert any(r.severity is Severity.WARN and "not in a known pack" in r.title for r in res)


def _doc_with_pack_reference(doc):
    wf = doc["data"][0]["workflows"][0]
    wf["steps"].append({"@type": "WorkflowStep", "name": "Run pack playbook",
                        "stepType": "/api/3/workflow_step_types/0bfed618-0316-11e7-93ae-92361f002671",
                        "uuid": "aaaaaaaa-0000-4000-8000-000000000009", "left": "20", "top": "380",
                        "arguments": _ref(PACK_UUID)})
    return doc


def test_process_covers_the_pack_reference_and_lists_the_pack(doc, meta, write_json):
    hub = _hub()
    meta = dict(meta, solution_packs=[{"name": PACK, "min_version": "1.2.0"}])
    res = process(meta, write_json(_doc_with_pack_reference(doc)), "maintainer", hub)
    ids = {c["id"]: c["severity"] for c in res.detail["checks"]}
    assert "deps.missing-reference" not in ids
    assert ids["deps.pack-playbook"] == "info"
    rows = res.detail["dependencies"]["solutionPacks"]
    assert rows == [{"name": PACK, "version": "1.2.0", "hub": "available", "hubVersion": "1.2.0",
                     "minimum": True}]
    steps = [s for s in res.detail["setup"] if s["kind"] == "install-pack"]
    assert steps and "1.2.0 or later" in steps[0]["detail"]


def test_process_without_the_declaration_keeps_the_warning(doc, meta, write_json):
    res = process(meta, write_json(_doc_with_pack_reference(doc)), "maintainer", _hub())
    ids = {c["id"]: c["severity"] for c in res.detail["checks"]}
    assert ids.get("deps.missing-reference") == "warn"
    assert res.detail["dependencies"]["solutionPacks"] == []


def test_process_applies_official_fork_and_shows_its_reason(doc, meta, write_json):
    wf = doc["data"][0]["workflows"][0]
    steps = [(s["name"], s["stepType"].rsplit("/", 1)[-1]) for s in wf["steps"]]
    hub = _hub(official_structures={structure_key(steps): "fortiManagerZTPFlow-1.2.0"})
    meta = dict(meta, official_fork=[{"playbook": wf["name"], "of": PACK_NAME,
                                      "reason": "fixes the oid typo in the policy package lookup"}])
    res = process(meta, write_json(doc), "maintainer", hub)
    ids = {c["id"]: c for c in res.detail["checks"]}
    assert "provenance.official-structure" not in ids
    assert ids["provenance.official-fork"]["severity"] == "info"
    assert "oid typo" in ids["provenance.official-fork"]["detail"]
    assert res.decision != "reject"


def test_process_rejects_official_copy_that_is_not_named(doc, meta, write_json):
    wf = doc["data"][0]["workflows"][0]
    steps = [(s["name"], s["stepType"].rsplit("/", 1)[-1]) for s in wf["steps"]]
    hub = _hub(official_structures={structure_key(steps): "fortiManagerZTPFlow-1.2.0"})
    res = process(meta, write_json(doc), "maintainer", hub)
    assert res.decision == "reject"
    assert "Matches an official playbook" in res.reasons
