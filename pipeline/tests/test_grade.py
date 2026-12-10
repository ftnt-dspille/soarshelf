from pathlib import Path
from soarshelf.grade import grade_all, grade_connector, _letter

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
