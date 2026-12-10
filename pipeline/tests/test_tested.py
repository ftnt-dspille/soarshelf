import json

import pytest
import yaml

from soarshelf import verify
from soarshelf.build import curated
from soarshelf.process import _tested, _tests

MANUAL = "f414d039-bb0d-4e59-9c39-a8f1e880b18a"  # manual trigger step type
SHA = "a" * 64
V1 = {"platform": "8.0.0", "version": "1.0.0", "sha256": SHA, "result": "ran", "playbooks": ["A"]}


def test_tests_drop_bad_entries_and_sort_newest_platform_first():
    meta = {"tested": [
        {"platform": "7.6.5", "version": "1.0.0", "result": "imported"},
        V1,
        {"platform": "8.0.0", "version": "1.0.0", "result": "passed"},   # unknown result
        {"version": "1.0.0", "result": "ran"},                            # no platform
        "8.0.0",
    ]}
    assert [(t["platform"], t["result"]) for t in _tests(meta, "1.0.0", SHA)] == [("8.0.0", "ran"), ("7.6.5", "imported")]
    assert _tests({"tested": "yes"}, "1.0.0", SHA) == []


def test_tested_only_vouches_for_the_exact_file_and_version():
    meta = {"tested": [V1, {"platform": "8.0.0", "version": "1.1.0", "sha256": "b" * 64, "result": "imported"}]}
    assert _tested(_tests(meta, "1.0.0", SHA)) == {"platform": "8.0.0", "result": "ran"}
    assert _tested(_tests(meta, "1.1.0", "b" * 64)) == {"platform": "8.0.0", "result": "imported"}
    assert _tested(_tests(meta, "2.0.0", SHA)) is None
    # same version, different payload (or a record without a hash): no badge
    assert _tested(_tests(meta, "1.0.0", "c" * 64)) is None
    # No sha256 on the record: the version alone vouches for it.
    assert _tested(_tests({"tested": [{**V1, "sha256": ""}]}, "1.0.0", SHA)) == {"platform": "8.0.0", "result": "ran"}
    # A sha256 that differs from the download does not vouch for it.
    assert _tested(_tests({"tested": [{**V1, "sha256": "c" * 64}]}, "1.0.0", SHA)) is None


def test_process_carries_tests(doc, hub, meta, write_json):
    from soarshelf.process import process

    import hashlib

    path = write_json(doc)
    meta["tested"] = [V1]
    assert process(meta, path, "contributor", hub).detail["tested"] is None      # hash of another file
    sha = process(meta, path, "contributor", hub).detail["download"]["sha256"]
    meta["tested"] = [{**V1, "sha256": sha}]
    detail = process(meta, path, "contributor", hub).detail
    assert detail["tested"] == {"platform": "8.0.0", "result": "ran"}
    assert detail["tests"][0]["playbooks"] == ["A"]


def _write(content, name, body):
    (content / "collections").mkdir(exist_ok=True)
    (content / "collections" / f"{name}.yaml").write_text(yaml.safe_dump(body))


def test_curated_keeps_order_and_reports_missing_items(tmp_path):
    published = {"a": {}, "b": {}}
    _write(tmp_path, "start", {"title": "Start", "summary": "s", "featured": True,
                               "items": ["b", {"slug": "a", "note": "then this"}, "b"]})
    _write(tmp_path, "gone", {"title": "Gone", "summary": "s", "items": ["a", "removed-item"]})
    _write(tmp_path, "Bad Name", {"title": "x", "summary": "s", "items": ["a"]})
    lists, errors = curated(tmp_path, published)
    assert [c["slug"] for c in lists] == ["start", "gone"]          # featured first
    assert [i["slug"] for i in lists[0]["items"]] == ["b", "a"]     # order kept, duplicate dropped
    assert lists[0]["items"][1]["note"] == "then this"
    assert any("removed-item" in e for e in errors)
    assert any("Bad Name" in e for e in errors)


def test_curated_without_folder_is_empty(tmp_path):
    assert curated(tmp_path, {}) == ([], [])


def test_scratch_copy_renames_and_regenerates_only_export_uuids(doc):
    (copy,), names = verify.scratch_copy(doc["data"], {"Enrich IP"})
    text = json.dumps(copy)
    for old in ("11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222",
                "aaaaaaaa-0000-4000-8000-000000000001"):
        assert old not in text
    # platform objects keep their ids: step types, teams, connector configs
    assert MANUAL in text and "33333333-3333-4333-8333-333333333333" in text
    assert "44444444-4444-4444-8444-444444444444" in text
    assert copy["name"].startswith(verify.PREFIX)
    wf = copy["workflows"][0]
    assert names == {"Enrich IP": wf["uuid"]}
    assert wf["isActive"] is True                                  # manual trigger, asked to run
    # routes still point at the renamed steps
    step_iris = {f"/api/3/workflow_steps/{s['uuid']}" for s in wf["steps"]}
    assert {r["sourceStep"] for r in wf["routes"]} <= step_iris


def test_scratch_copy_never_switches_on_record_triggers(doc):
    from soarshelf import config

    on_create = next(k for k, v in config.TRIGGER_LABELS.items() if v == "On create")
    doc["data"][0]["workflows"][0]["steps"][0]["stepType"] = f"/api/3/workflow_step_types/{on_create}"
    (copy,), _ = verify.scratch_copy(doc["data"], set())
    assert copy["workflows"][0]["isActive"] is False
    with pytest.raises(verify.VerifyError, match="trigger"):
        verify.scratch_copy(doc["data"], {"Enrich IP"})


def _tested_in(tmp_path):
    return yaml.safe_load((tmp_path / "meta.yaml").read_text())["tested"]


def _item(tmp_path):
    (tmp_path / "meta.yaml").write_text(yaml.safe_dump({"title": "x", "version": "1.0.0"}))
    return tmp_path


def test_record_merges_same_version_and_never_downgrades(tmp_path):
    item = _item(tmp_path)
    verify.record(item, {"platform": "8.0.0", "version": "1.0.0", "result": "imported", "playbooks": []})
    verify.record(item, {**V1}, "Called with base 7.")
    verify.record(item, {"platform": "8.0.0", "version": "1.0.0", "result": "imported", "playbooks": []})
    assert _tested_in(item) == [{**V1, "notes": "Called with base 7."}]


def test_record_keeps_branch_evidence_and_notes_from_both_runs(tmp_path):
    item = _item(tmp_path)
    verify.record(item, {**V1, "playbooks": ["A", "B"]}, "First run: A and B.")
    verify.record(item, {**V1, "playbooks": ["B", "C"]}, "Second run: B and C.")
    (entry,) = _tested_in(item)
    assert entry["playbooks"] == ["A", "B", "C"]             # B listed once
    assert entry["notes"] == "First run: A and B. Second run: B and C."
    assert entry["result"] == "ran" and entry["sha256"] == SHA


def test_record_dedupes_identical_runs(tmp_path):
    item = _item(tmp_path)
    for _ in range(3):
        verify.record(item, {**V1}, "Same note.")
    (entry,) = _tested_in(item)
    assert entry["playbooks"] == ["A"] and entry["notes"] == "Same note."


def test_record_keeps_older_branches_when_a_later_run_imports_only(tmp_path):
    item = _item(tmp_path)
    verify.record(item, {**V1}, "Branches from the run.")
    verify.record(item, {"platform": "8.0.0", "version": "1.0.0", "sha256": SHA, "result": "imported",
                         "playbooks": []}, "Import check only.")
    (entry,) = _tested_in(item)
    assert entry["result"] == "ran" and entry["playbooks"] == ["A"]
    assert entry["notes"] == "Branches from the run. Import check only."


def test_record_keeps_a_different_payload_as_its_own_entry(tmp_path):
    item = _item(tmp_path)
    verify.record(item, {**V1}, "Old payload.")
    verify.record(item, {**V1, "sha256": "c" * 64, "playbooks": ["Z"]}, "New payload.")
    tested = _tested_in(item)
    assert [(t["sha256"], t["playbooks"]) for t in tested] == [("c" * 64, ["Z"]), (SHA, ["A"])]
    # the badge follows the sha256 of today's build, so each entry vouches only for its own file
    assert _tested(_tests({"tested": tested}, "1.0.0", "c" * 64)) == {"platform": "8.0.0", "result": "ran"}
    assert _tested(_tests({"tested": tested}, "1.0.0", SHA)) == {"platform": "8.0.0", "result": "ran"}


def test_record_keeps_other_platforms_and_versions(tmp_path):
    item = _item(tmp_path)
    verify.record(item, {**V1})
    verify.record(item, {**V1, "platform": "8.0.1"})
    verify.record(item, {**V1, "version": "1.1.0"})
    assert sorted((t["platform"], t["version"]) for t in _tested_in(item)) == [
        ("8.0.0", "1.0.0"), ("8.0.0", "1.1.0"), ("8.0.1", "1.0.0")]


def test_a_decoy_manual_step_does_not_unlock_a_record_trigger(doc):
    """triggerStep is what fires; a manual-looking step listed first must not count."""
    from soarshelf import config

    on_create = next(k for k, v in config.TRIGGER_LABELS.items() if v == "On create")
    wf = doc["data"][0]["workflows"][0]
    real = {"@type": "WorkflowStep", "name": "Real trigger", "uuid": "aaaaaaaa-0000-4000-8000-0000000000ff",
            "stepType": f"/api/3/workflow_step_types/{on_create}", "arguments": {"resource": "alerts"}}
    wf["steps"].append(real)
    wf["triggerStep"] = "/api/3/workflow_steps/aaaaaaaa-0000-4000-8000-0000000000ff"
    assert verify._trigger(wf) == "Unknown"
    with pytest.raises(verify.VerifyError):
        verify.scratch_copy(doc["data"], {"Enrich IP"})
    wf["triggerStep"] = "/api/3/workflow_steps/aaaaaaaa-0000-4000-8000-000000000001"   # manual, but another step is unsafe
    assert verify._trigger(wf) == "Unknown"
    del wf["triggerStep"]
    assert verify._trigger(wf) == "Unknown"


def test_uppercase_uuids_are_regenerated_too(doc):
    upper = "22222222-2222-4222-8222-22222222ABCD"
    wf = doc["data"][0]["workflows"][0]
    wf["uuid"] = upper
    (copy,), _ = verify.scratch_copy(doc["data"], set())
    assert upper.lower() not in json.dumps(copy).lower()


def test_duplicate_or_empty_step_ids_make_the_trigger_unknown(doc):
    wf = doc["data"][0]["workflows"][0]
    assert verify._trigger(wf) == "Manual trigger"
    wf["steps"][1]["uuid"] = wf["steps"][0]["uuid"]          # a second step claims the trigger's id
    assert verify._trigger(wf) == "Unknown"
    wf["steps"][1]["uuid"] = ""
    assert verify._trigger(wf) == "Unknown"
