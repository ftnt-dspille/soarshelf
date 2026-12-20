import json
from pathlib import Path

import pytest

from soarshelf.grade import grade_all, grade_connector, _letter, needs_use_case_note, playbook_shape, quality_gaps, quality_for_item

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


def test_needs_use_case_note_matches_the_three_playbook_gaps():
    # Exactly the three playbook gaps: ingestion only, no use-case playbooks
    # (wrappers/ingestion only), or too few use-case playbooks for the op count.
    sig = lambda total, uc: {"playbooks_total": total, "playbooks_use_case": uc}
    assert not needs_use_case_note(sig(0, 0), 30)      # "no playbooks" is its own gap, not one of the three
    assert needs_use_case_note(sig(3, 0), 10)          # ingestion playbooks only
    assert needs_use_case_note(sig(8, 0), 9)           # no use-case playbooks (wrappers/ingestion only)
    assert needs_use_case_note(sig(30, 2), 29)         # few for the op count
    assert needs_use_case_note(sig(1, 2), 20)          # boundary: uc < 3 and n_ops == 20
    assert not needs_use_case_note(sig(5, 2), 19)      # under 20 ops, 1-2 use cases are fine
    assert not needs_use_case_note(sig(30, 3), 95)     # 3+ use-case playbooks never qualify
    assert not needs_use_case_note(sig(23, 23), 95)


def test_quality_for_item_shapes_the_report_gaps_for_the_site(tmp_path):
    conn = tmp_path / "acme"
    top = conn / "package" / "acme"
    top.mkdir(parents=True)
    (top / "info.json").write_text(json.dumps({
        "name": "acme", "description": "Does one thing.",
        "operations": [{"operation": "get_device", "title": "Get Device",
                        "output_schema": {"type": "object"}}] * 25}))
    (top / "playbooks").mkdir()
    (top / "playbooks" / "playbooks.json").write_text(json.dumps(
        {"data": [{"workflows": [{"name": "Get Device"} for _ in range(8)]}]}))
    q = quality_for_item(conn)
    assert q is not None
    assert q["gaps"][:4] == ["no use-case playbooks (wrappers/ingestion only)", "stub health check",
                             "not live-verified", "no offline tests"]
    assert "no response mocks: tests/mockpack/ holds no pack" in q["gaps"]
    assert q["playbooks"] == {"useCase": 0, "wrappers": 8, "ingestion": 0}
    assert q["needsUseCasePlaybooks"] is True


def test_quality_for_item_manifest_only_listing_has_no_playbook_note(tmp_path):
    # Listed by manifest only: no packaged playbooks, so the report says "no playbooks".
    # That is not one of the three playbook gaps, so the item page shows no note.
    conn = tmp_path / "acme"
    top = conn / "package" / "acme"
    top.mkdir(parents=True)
    (top / "info.json").write_text(json.dumps({"name": "acme", "operations": []}))
    q = quality_for_item(conn)
    assert q is not None
    assert q["gaps"][0] == "no playbooks"
    assert q["needsUseCasePlaybooks"] is False
    assert q["playbooks"] == {"useCase": 0, "wrappers": 0, "ingestion": 0}


def test_quality_for_item_without_a_packaged_manifest(tmp_path):
    # The grader reads the packaged manifest (package/**/info.json) only, so a
    # directory without one has no grade and the build shows no gaps for it.
    (tmp_path / "info.json").write_text(json.dumps({"name": "acme", "operations": []}))
    (tmp_path / "empty").mkdir()
    assert quality_for_item(tmp_path / "empty") is None
    assert quality_for_item(tmp_path) is None


def test_mock_signals_without_mockpack_package_does_not_crash(tmp_path, monkeypatch):
    """The submission intake workflow has no mockpack package: a pack with mocks is left ungraded."""
    import builtins
    from soarshelf import grade

    pack = tmp_path / "tests" / "mockpack"
    pack.mkdir(parents=True)
    (pack / "pack.json").write_text("{}")
    real_import = builtins.__import__

    def no_mockpack(name, *a, **k):
        if name.split(".")[0] == "mockpack":
            raise ModuleNotFoundError(name)
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_mockpack)
    out = grade.mock_signals(tmp_path, ["get_thing"])
    assert out["success"] == 0 and out["points"] == 0.0
    assert out["gaps"] == ["response mocks not graded: the mockpack package is not installed here"]
