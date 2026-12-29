"""The score of a connector's use-case playbooks."""

from __future__ import annotations

import json

from soarshelf.grade import playbook_quality

INFO = {"name": "acme", "operations": [{"operation": o, "title": o.replace("_", " ").title()}
                                       for o in ("get_host", "block_ip", "create_note", "delete_note")]}


def _step(name, operation=None, **arguments):
    if operation:
        arguments.update(connector="acme", operation=operation)
    return {"uuid": name, "name": name, "arguments": arguments}


def _playbook(name, steps, uuid=None):
    """The steps run one after the other."""
    routes = [{"sourceStep": f"/api/3/workflow_steps/{a['uuid']}", "targetStep": f"/api/3/workflow_steps/{b['uuid']}"}
              for a, b in zip(steps, steps[1:])]
    return {"uuid": uuid or name, "name": name, "steps": steps, "routes": routes}


def _score(tmp_path, *playbooks):
    (tmp_path / "playbooks").mkdir()
    (tmp_path / "playbooks" / "playbooks.json").write_text(json.dumps({"data": [{"workflows": list(playbooks)}]}))
    return playbook_quality(tmp_path, INFO)


def _contain(*, approve: bool):
    steps = [_step("look", "get_host"), _step("decide", conditions=[{}])]
    if approve:
        steps.append(_step("ask", response_mapping={}))
    steps += [_step("block", "block_ip"), _step("check", "get_host"), _step("note", "create_note"),
              _step("read", "get_host"), _step("end", summary="done")]
    return _playbook("Contain a bad address", steps)


def test_full_use_case_scores_all_but_the_unused_operation(tmp_path):
    found = _score(tmp_path, _contain(approve=True))
    assert found["score"] == 95 and found["grade"] == "A" and found["graded"] == 1
    assert found["gaps"] == ["1 operation(s) in no use-case playbook: delete_note"]


def test_destructive_step_without_approval_is_a_gap(tmp_path):
    found = _score(tmp_path, _contain(approve=False))
    assert found["parts"]["approval"] == 0
    assert any("no approval step" in g and "Contain a bad address" in g for g in found["gaps"])


def test_cleanup_and_giving_back_need_no_approval(tmp_path):
    tidy = _playbook("Note round trip", [_step("a", "create_note"), _step("b", "delete_note"), _step("c", "get_host")])
    back = _playbook("Restore the note", [_step("d", "delete_note"), _step("e", "get_host")])
    assert _score(tmp_path, tidy, back)["parts"]["approval"] == 1


def test_wrappers_and_ingestion_are_not_scored(tmp_path):
    assert _score(tmp_path,
                  _playbook("Get Host", [_step("a", "get_host"), _step("b", "block_ip")]),
                  _playbook("Look up one address", [_step("c", "get_host")]),
                  _playbook("Ingest hosts", [_step("d", "get_host"), _step("e", "create_note")])) is None


def test_a_called_playbook_is_part_of_its_caller(tmp_path):
    child = _playbook("Block and confirm", [_step("x", "block_ip"), _step("y", "get_host")], uuid="child")
    parent = _playbook("Respond to an address",
                       [_step("ask", response_mapping={}),
                        _step("call", workflowReference="/api/3/workflows/child"),
                        _step("end", summary="done")])
    found = _score(tmp_path, parent, child)
    assert found["graded"] == 1
    assert found["parts"]["chains"] == 1 and found["parts"]["approval"] == 1 and found["parts"]["readback"] == 1
