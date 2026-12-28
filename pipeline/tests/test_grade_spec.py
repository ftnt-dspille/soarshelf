"""The spec signals: typed output models, op-level error mocks, use-case playbooks run live."""
import json
from pathlib import Path

import yaml

from soarshelf import grade as G


def _connector(root: Path, ops, typed_src=None, meta=None) -> Path:
    conn = root / "connectors" / "acme"
    pkg = conn / "package" / "acme"
    pkg.mkdir(parents=True)
    (pkg / "info.json").write_text(json.dumps({"name": "acme", "description": "d", "operations": [
        {"operation": o, "title": o, "description": "x", "output_schema": {"a": "", "b": "", "c": ""}} for o in ops]}))
    if typed_src is not None:
        (pkg / "typed").mkdir()
        (pkg / "typed" / "models.py").write_text(typed_src)
    (conn / "meta.yaml").write_text(yaml.safe_dump(meta or {}))
    return conn


def _stub(pack: Path, op, case, step, kind, status, auth, prov="recorded"):
    (pack / "mappings").mkdir(parents=True, exist_ok=True)
    (pack / "mappings" / f"{op}--{case}--{step:02d}.json").write_text(json.dumps({
        "request": {"method": "GET", "urlPath": "/x"}, "response": {"status": status},
        "metadata": {"mockpack": {"operation": op, "case": case, "step": step, "kind": kind,
                                  "provenance": prov, "auth": auth}}}))


def test_typed_output_ops_reads_the_operation_model_map(tmp_path):
    conn = _connector(tmp_path, ["get_a", "get_b"], typed_src=(
        "OPERATION_MODELS: dict = {'get_a': (int, int)}\nOTHER = {'get_b': 1}\n"))
    g = G.grade_connector(conn)
    assert g.signals["typed_models_frac"] == 0.5
    assert g.signals["ops_without_typed_model"] == ["get_b"]
    assert any("1 op(s) without a typed output model: get_b" in x for x in g.signals["gaps"])


def test_no_typed_package_scores_no_model_points(tmp_path):
    with_models = G.grade_connector(_connector(tmp_path / "a", ["get_a"], typed_src="OUTPUT_MODELS = {'get_a': 1}\n"))
    without = G.grade_connector(_connector(tmp_path / "b", ["get_a"]))
    assert with_models.signals["typed_models_frac"] == 1.0 and without.signals["typed_models_frac"] == 0.0
    assert "no typed output models" in without.signals["gaps"]
    assert with_models.quality - without.quality == 8


def test_a_sign_in_failure_is_not_an_error_class_for_the_operation(tmp_path):
    conn = _connector(tmp_path, ["get_a", "get_b"])
    pack = conn / "package" / "acme" / "tests" / "mockpack"
    pack.mkdir(parents=True)
    (pack / "pack.json").write_text("{}")
    for op in ("get_a", "get_b"):
        _stub(pack, op, "ok-normal", 0, "success", 200, False)
        _stub(pack, op, "ok-normal", 1, "success", 200, True)
        _stub(pack, op, "err-401", 0, "error", 401, False)       # the token request refused
    _stub(pack, "get_a", "err-404", 0, "error", 200, False)       # token fine ...
    _stub(pack, "get_a", "err-404", 1, "error", 404, True)        # ... the call itself 404s
    rm = G.grade_connector(conn).signals["response_mocks"]
    assert (rm["success"], rm["error"], rm["missing_error"]) == (2, 1, ["get_b"])
    assert "get_b: error mocks are sign-in failures only" in G.grade_connector(conn).signals["gaps"]


def test_use_case_playbooks_run_live_come_from_linked_items(tmp_path, monkeypatch):
    from soarshelf.refs import RefTarget
    conn = _connector(tmp_path, ["get_a"], meta={"use_cases": ["a", "b"]})
    for slug, tested in (("pb-live", [{"result": "ran", "playbooks": ["P1", "P2"]}]),
                         ("pb-imported", [{"result": "imported"}])):
        (tmp_path / "playbooks" / slug).mkdir(parents=True)
        (tmp_path / "playbooks" / slug / "meta.yaml").write_text(yaml.safe_dump({"tested": tested}))
    targets = {u: RefTarget(slug, "n", frozenset({"acme"}), {}, {}, frozenset())
               for u, slug in (("u1", "pb-live"), ("u2", "pb-imported"))}
    monkeypatch.setattr("soarshelf.refs.scan", lambda root: targets)
    G.linked_playbook_items.cache_clear()
    g = G.grade_connector(conn)
    G.linked_playbook_items.cache_clear()
    assert g.signals["live_use_case_playbooks"] == 2
    assert "use-case playbooks not run live: pb-imported" in g.signals["gaps"]
    assert "no use-case playbook run live" not in g.signals["gaps"]


def test_mockcov_fallback_matches_the_report_shape(tmp_path):
    from soarshelf import mockcov
    pack = tmp_path / "p"
    _stub(pack, "get_a", "ok-normal", 0, "success", 200, True, prov="derived")
    rep = mockcov.report(pack, ["get_a", "get_b"])
    assert rep["operations"]["get_a"]["success"] is True
    assert rep["operations"]["get_a"]["cases"]["ok-normal"]["provenance"] == "derived"
    assert "get_a: only derived mocks" in rep["gaps"] and "get_b: no success mock" in rep["gaps"]


def test_pwsh_cases_are_graded_like_a_pack(tmp_path):
    """A PowerShell connector keeps recorded cmdlet runs under tests/mockpack/pwsh/cases; they count per operation."""
    import json
    from soarshelf.mockcov import pwsh_op_errors, pwsh_report
    cases = tmp_path / "pwsh" / "cases"
    cases.mkdir(parents=True)

    def put(op, case, prov, exit_code):
        (cases / f"{op}--{case}.json").write_text(json.dumps(
            {"operation": op, "case": case, "provenance": prov, "response": {"exit_code": exit_code}}))
    put("get_mailbox", "ok-list", "recorded", 0)
    put("get_mailbox", "err-not-found", "recorded", 1)
    put("block_sender", "ok-normal", "derived", 0)
    rep = pwsh_report(tmp_path, ["get_mailbox", "block_sender", "get_connectors"])
    assert rep["operations"]["get_mailbox"]["success"] and rep["operations"]["get_mailbox"]["error_classes"] == ["err-not-found"]
    assert "block_sender: no error-class mock" in rep["gaps"] and "block_sender: only derived mocks" in rep["gaps"]
    assert "get_connectors: no success mock" in rep["gaps"]
    assert pwsh_op_errors(tmp_path) == {"get_mailbox": {"err-not-found"}}


def test_merge_reports_unions_cases_per_operation():
    from soarshelf.mockcov import merge_reports
    a = {"operations": {"op": {"success": True, "error_classes": [], "cases": {"ok": {"kind": "success", "provenance": "derived"}}}}}
    b = {"operations": {"op": {"success": False, "error_classes": ["err-x"], "cases": {"err-x": {"kind": "error", "provenance": "recorded"}}}}}
    m = merge_reports([a, b], ["op", "other"])
    assert m["operations"]["op"]["success"] and m["operations"]["op"]["error_classes"] == ["err-x"]
    assert "other: no success mock" in m["gaps"] and not any(g.startswith("op:") and "no" in g for g in m["gaps"])


def _mocks(ops=4, success=4, real=4, error=4):
    return {"ops": ops, "success": success, "success_recorded": real, "error": error}


def test_v2_cap_needs_everything_offline_and_real_for_an_a():
    def cap(offline_tests=True, name="acme-v2", **k):
        return G.v2_quality_cap(name, _mocks(**k), offline_tests)
    assert cap() == (100, [])
    assert cap(name="acme", success=0, real=0, error=0, offline_tests=False) == (100, [])   # only v2 is held to it
    assert cap(ops=0, success=0, real=0, error=0) == (100, [])
    assert cap(name="acmev2", success=3, real=3)[0] == 69                  # one operation cannot run offline
    assert cap(real=0)[0] == 69                                            # all hand-written
    assert cap(offline_tests=False)[0] == 69
    assert cap(real=3)[0] == 84 and "1 of 4 operations have no real response" in cap(real=3)[1][0]
    assert cap(error=3)[0] == 84 and "1 of 4 operations have no saved refusal" in cap(error=3)[1][0]


def test_a_v2_connector_is_held_down_until_it_works_offline(tmp_path, monkeypatch):
    monkeypatch.setattr(G, "_V2_CAP_OFFLINE", 5)
    monkeypatch.setattr(G, "_V2_CAP_REAL", 20)
    conn = _connector(tmp_path, ["get_a", "get_b"], meta={"tests": {"offline": True}})
    info = conn / "package" / "acme" / "info.json"
    doc = json.loads(info.read_text())
    pack = conn / "package" / "acme" / "tests" / "mockpack"
    pack.mkdir(parents=True)
    (pack / "pack.json").write_text("{}")
    _stub(pack, "get_a", "ok-normal", 0, "success", 200, True)
    assert G.grade_connector(conn).quality > 20                             # named acme: no limit
    info.write_text(json.dumps({**doc, "name": "acme-v2"}))
    g = G.grade_connector(conn)
    assert g.quality == 5 and "1 of 2 operations have no saved response" in g.signals["gaps"][0]
    _stub(pack, "get_b", "ok-normal", 0, "success", 200, True, prov="derived")
    g = G.grade_connector(conn)                                             # runs offline, not all real
    assert g.quality == 20 and "1 of 2 operations have no real response" in g.signals["gaps"][0]
    _stub(pack, "get_b", "ok-real", 0, "success", 200, True)
    assert G.grade_connector(conn).quality == 20                            # no refusals yet
    for op in ("get_a", "get_b"):
        _stub(pack, op, "err-404", 0, "error", 404, True, prov="derived")
    g = G.grade_connector(conn)
    assert g.quality > 20 and not any(x.startswith("v2 requirement") for x in g.signals["gaps"])


def test_a_real_response_for_every_operation_stands_in_for_a_live_suite(tmp_path):
    def quality(root, prov):
        conn = _connector(root, ["get_a"])
        pack = conn / "package" / "acme" / "tests" / "mockpack"
        pack.mkdir(parents=True)
        (pack / "pack.json").write_text("{}")
        _stub(pack, "get_a", "ok-normal", 0, "success", 200, True, prov=prov)
        return G.grade_connector(conn).quality
    assert quality(tmp_path / "a", "recorded") - quality(tmp_path / "b", "derived") == 6     # 3 mocks + 3 testing


def test_the_gate_refuses_a_new_v2_connector_that_cannot_run_offline(tmp_path, monkeypatch, capsys):
    def grade(**k):
        cap, gaps = G.v2_quality_cap("acme-v2", _mocks(**k), True)
        return G.Grade(slug="acme-v2", n_ops=4, quality=min(90, cap), quality_grade="", use_case=90,
                       use_case_grade="A", signals={"gaps": gaps, "response_mocks": _mocks(**k)})
    monkeypatch.setattr(G, "grade_all", lambda content: [grade(success=3, real=3)])
    assert G.run(tmp_path, gate=True, min_quality=70, min_use_case=70) == 1
    assert "v2 requirement: cannot run fully offline" in capsys.readouterr().out
    monkeypatch.setattr(G, "grade_all", lambda content: [grade(real=1)])
    assert G.run(tmp_path, gate=True, min_quality=70, min_use_case=70) == 0
