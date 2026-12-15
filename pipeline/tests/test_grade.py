import json
from pathlib import Path

import pytest

from soarshelf.grade import grade_all, grade_connector, _letter, playbook_shape, quality_gaps

CONTENT = Path(__file__).resolve().parents[2] / "content"


def test_letter_boundaries():
    assert _letter(85) == "A" and _letter(84.9) == "B"
    assert _letter(40) == "D" and _letter(39) == "F"


def test_grade_all_covers_every_connector():
    grades = grade_all(CONTENT)
    on_disk = {p.parent.name for p in CONTENT.glob("connectors/*/meta.yaml")}
    graded = {g.slug for g in grades}
    # every connector with an info.json is graded; grades sorted high-to-low quality
    assert graded <= on_disk and len(graded) >= 40
    qs = [g.quality for g in grades]
    assert qs == sorted(qs, reverse=True)
    for g in grades:
        assert 0 <= g.quality <= 100 and 0 <= g.use_case <= 100
        assert g.quality_grade in "ABCDF" and g.use_case_grade in "ABCDF"


def test_signals_present():
    g = grade_connector(CONTENT / "connectors" / "smtp-ng")
    assert g is not None
    assert set(g.signals) >= {
        "out_schema_frac", "real_health_check", "verified", "action",
        "tests_offline", "tests_e2e", "coverage",
    }


def test_gate_flags_weak_connectors(capsys):
    from soarshelf.grade import run
    # Full-catalog gate at the B floor: the catalog has sub-B connectors, so it fails.
    rc = run(CONTENT, gate=True, min_quality=70, min_use_case=70)
    assert rc == 1
    assert "FAIL" in capsys.readouterr().out


def test_gate_passes_with_floor_zero(capsys):
    from soarshelf.grade import run
    rc = run(CONTENT, gate=True, min_quality=0, min_use_case=0)
    assert rc == 0


def test_gate_lets_existing_connector_improve_but_not_regress(monkeypatch, capsys):
    from soarshelf import grade as G
    weak = min(G.grade_all(CONTENT), key=lambda g: g.use_case)
    monkeypatch.setattr(G, "changed_connectors", lambda c, b: {weak.slug})
    lower = type(weak)(**{**weak.__dict__, "quality": weak.quality - 1})
    monkeypatch.setattr(G, "base_grades", lambda c, b, s: {weak.slug: lower})
    assert G.run(CONTENT, gate=True, min_quality=70, min_use_case=70, base="x") == 0
    higher = type(weak)(**{**weak.__dict__, "quality": weak.quality + 1})
    monkeypatch.setattr(G, "base_grades", lambda c, b, s: {weak.slug: higher})
    assert G.run(CONTENT, gate=True, min_quality=70, min_use_case=70, base="x") == 1
    monkeypatch.setattr(G, "base_grades", lambda c, b, s: {})
    assert G.run(CONTENT, gate=True, min_quality=70, min_use_case=70, base="x") == 1


def test_playbook_shape_flags_ingestion_only_and_wrappers(tmp_path):
    import json
    from soarshelf.grade import playbook_shape, quality_gaps

    pkg = tmp_path / "pkg"
    (pkg / "playbooks").mkdir(parents=True)
    names = [">> Acme > Init Macros", "> Acme > Fetch", "Acme > Ingest"]
    (pkg / "playbooks" / "playbooks.json").write_text(
        json.dumps({"data": [{"workflows": [{"name": n} for n in names]}]}))
    shape = playbook_shape(pkg, [{"title": "Get Device", "operation": "get_device"}])
    assert shape == dict(total=3, ingestion=3, wrappers=0, use_case=0)
    sig = dict(out_schema_frac=1.0, real_health_check=True, verified=True, tests_offline=True)
    assert quality_gaps(shape, sig, 10) == ["ingestion playbooks only"]

    names = ["Get Device", "Acme: Get Device", "Contain Host and Notify"]
    (pkg / "playbooks" / "playbooks.json").write_text(
        json.dumps({"data": [{"workflows": [{"name": n} for n in names]}]}))
    shape = playbook_shape(pkg, [{"title": "Get Device", "operation": "get_device"}])
    assert (shape["wrappers"], shape["use_case"]) == (2, 1)


# --- edge cases: playbook_shape / quality_gaps --------------------------------------

_GOOD_SIG = dict(out_schema_frac=1.0, real_health_check=True, verified=True, tests_offline=True)


def _pkg_with_playbooks_json(tmp_path: Path, text: str) -> Path:
    """Connector package dir with a playbooks/playbooks.json holding `text`."""
    (tmp_path / "playbooks").mkdir()
    (tmp_path / "playbooks" / "playbooks.json").write_text(text)
    return tmp_path


def test_playbook_shape_without_a_playbooks_dir(tmp_path):
    shape = playbook_shape(tmp_path, [{"title": "Get Device", "operation": "get_device"}])
    assert shape == dict(total=0, ingestion=0, wrappers=0, use_case=0)
    assert quality_gaps(shape, _GOOD_SIG, 10) == ["no playbooks"]


@pytest.mark.parametrize("text", [
    pytest.param('{"data": [{"workflows": [', id="truncated-json"),
    pytest.param("", id="empty-file"),
])
def test_playbook_shape_skips_unparseable_playbooks_json(tmp_path, text):
    pkg = _pkg_with_playbooks_json(tmp_path, text)
    shape = playbook_shape(pkg, [{"title": "Get Device", "operation": "get_device"}])
    assert shape == dict(total=0, ingestion=0, wrappers=0, use_case=0)
    assert quality_gaps(shape, _GOOD_SIG, 10) == ["no playbooks"]


@pytest.mark.parametrize("text", [
    pytest.param("[]", id="top-level-list"),
    pytest.param('"Enrichment"', id="top-level-string"),
    pytest.param("null", id="top-level-null"),
    pytest.param('{"data": "Enrichment"}', id="data-is-string"),
    pytest.param('{"data": [{"workflows": "Get Version"}]}', id="workflows-is-string"),
])
@pytest.mark.xfail(strict=True, reason="bug: a playbooks.json that parses but has the wrong shape "
                                        "raises AttributeError from playbook_shape instead of "
                                        "being skipped like unparseable JSON; grade_connector does not "
                                        "guard it, so one such package crashes the whole grade report")
def test_playbook_shape_treats_wrong_shaped_playbooks_json_as_no_playbooks(tmp_path, text):
    pkg = _pkg_with_playbooks_json(tmp_path, text)
    shape = playbook_shape(pkg, [{"title": "Get Device", "operation": "get_device"}])
    assert shape == dict(total=0, ingestion=0, wrappers=0, use_case=0)
    assert quality_gaps(shape, _GOOD_SIG, 10) == ["no playbooks"]


def test_playbook_shape_collection_whose_only_playbook_is_named_after_an_operation(tmp_path):
    pkg = _pkg_with_playbooks_json(
        tmp_path, json.dumps({"data": [{"workflows": [{"name": "Get Version"}]}]}))
    ops = [{"title": "Get Version", "operation": "get_version"}]
    shape = playbook_shape(pkg, ops)
    assert shape == dict(total=1, ingestion=0, wrappers=1, use_case=0)
    assert quality_gaps(shape, _GOOD_SIG, 5) == ["no use-case playbooks (wrappers/ingestion only)"]


def test_playbook_shape_operation_named_playbook_with_an_ingest_flavoured_name(tmp_path):
    # Documents current behavior (a quirk, not asserted as ideal): the ingestion check
    # runs before the wrapper check, so a playbook named after an operation whose name
    # contains an ingestion verb ("Fetch ...") is counted as ingestion, and the report
    # says "ingestion playbooks only" rather than flagging a wrapper.
    pkg = _pkg_with_playbooks_json(
        tmp_path, json.dumps({"data": [{"workflows": [{"name": "Fetch Devices"}]}]}))
    shape = playbook_shape(pkg, [{"title": "Fetch Devices", "operation": "fetch_devices"}])
    assert shape == dict(total=1, ingestion=1, wrappers=0, use_case=0)
    assert quality_gaps(shape, _GOOD_SIG, 5) == ["ingestion playbooks only"]


def test_playbook_shape_with_zero_operations(tmp_path):
    # With no operations nothing can match a wrapper name, so the one playbook counts
    # as a use case; with n_ops=0 the few-use-cases gap must not fire.
    pkg = _pkg_with_playbooks_json(
        tmp_path, json.dumps({"data": [{"workflows": [{"name": "Get Device"}]}]}))
    shape = playbook_shape(pkg, [])
    assert shape == dict(total=1, ingestion=0, wrappers=0, use_case=1)
    assert quality_gaps(shape, _GOOD_SIG, 0) == []


def test_grade_connector_with_zero_operations(tmp_path):
    conn = tmp_path / "acme"
    top = conn / "package" / "acme"
    top.mkdir(parents=True)
    (top / "info.json").write_text(json.dumps({
        "name": "acme", "description": "Does one thing.", "operations": []}))
    g = grade_connector(conn)
    assert g is not None and g.n_ops == 0
    assert g.quality_grade == "F" and g.use_case == 0 and g.use_case_grade == "F"
    assert g.signals["gaps"] == ["no playbooks", "output schemas missing", "stub health check",
                                 "not live-verified", "no offline tests"]
