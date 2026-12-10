import json
from pathlib import Path

from soarshelf.grade import grade_widget, grade_widgets, widget_report_markdown
from soarshelf.build import alias_rules, write_redirects

CONTENT = Path(__file__).resolve().parents[2] / "content"

GOOD_INFO = {"name": "goodWidget", "title": "Good Widget", "subTitle": "Shows a tidy thing.",
             "version": "1.0.0", "metadata": {"description": "Shows a tidy thing.", "publisher": "Example Team"}}


def _widget(root: Path, info: dict, files: dict[str, str], top: str | None = None) -> Path:
    slug = root / "w"
    top = top or f"{info.get('name', 'x')}-{info.get('version', '0')}"
    pkg = slug / "package" / top
    pkg.mkdir(parents=True)
    (pkg / "info.json").write_text(json.dumps(info))
    for name, body in files.items():
        f = pkg / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(body)
    return slug


CLEAN_JS = ("angular.module('m').controller('goodWidget100Ctrl', goodWidget100Ctrl);\n"
            "function goodWidget100Ctrl($scope) { $scope.x = 1; }\n")


def test_clean_widget_scores_high_with_lint_and_readme(tmp_path):
    slug = _widget(tmp_path, GOOD_INFO, {
        "view.controller.js": CLEAN_JS,
        "view.html": "<div ng-controller=\"goodWidget100Ctrl\"></div>",
        "README.md": "# Good\n\n![shot](images/shot.png)\n",
        "images/shot.png": "x",
        "test/view.spec.js": "describe('x', () => {});",
    }, top="goodWidget-1.0.0")
    g = grade_widget(slug, lint=[])
    assert g is not None and g.lint == {"errors": 0, "warnings": 0}
    assert g.quality >= 90 and g.quality_grade == "A"
    assert g.dimensions["tests"] == (6, 10)
    assert isinstance(g.gaps, list)


def test_placeholder_text_and_missing_cleanup_are_gaps(tmp_path):
    info = {**GOOD_INFO, "subTitle": "One-line description shown in the widget picker.",
            "metadata": {"description": "Your Team builds this.", "publisher": "Your Team"}}
    slug = _widget(tmp_path, info, {
        "view.controller.js": CLEAN_JS.replace("$scope.x = 1;", "window.addEventListener('resize', f);"),
        "view.html": "<div></div>",
    })
    g = grade_widget(slug, lint=None)
    assert g.dimensions["manifest text"][0] == 0
    assert g.dimensions["lifecycle"][0] == 0
    assert g.dimensions["devkit lint"] == (0, 10)            # not run: scored zero and flagged
    assert g.lint is None and "devkit lint 0/10" in g.gaps


def test_lifecycle_credits_cleanup_on_destroy(tmp_path):
    js = ("function c($scope){\n window.addEventListener('resize', f);\n"
          " $scope.$on('$destroy', function(){ window.removeEventListener('resize', f); });\n}\n")
    slug = _widget(tmp_path, GOOD_INFO, {"view.controller.js": js, "view.html": "<div></div>"})
    assert grade_widget(slug, lint=[]).dimensions["lifecycle"] == (15.0, 15)
    no_destroy = js.replace("$scope.$on('$destroy'", "$scope.$on('x'")
    slug2 = _widget(tmp_path / "b", GOOD_INFO, {"view.controller.js": no_destroy, "view.html": "<div></div>"})
    assert grade_widget(slug2, lint=[]).dimensions["lifecycle"][0] < 15


def test_hard_coded_hosts_and_addresses_cost_points(tmp_path):
    js = CLEAN_JS + "var u = 'https://soar.evil.example.net/api'; var h = 'http://localhost:8080/x';\n"
    slug = _widget(tmp_path, GOOD_INFO, {"view.controller.js": js, "view.html": "<div></div>"})
    assert grade_widget(slug, lint=[]).dimensions["data access"][0] < 10


def test_identity_checks_asset_paths(tmp_path):
    html = "<script src=\"widgetAssets/js/missing.js\"></script><div></div>"
    slug = _widget(tmp_path, GOOD_INFO, {"view.controller.js": CLEAN_JS, "view.html": html})
    assert grade_widget(slug, lint=[]).dimensions["identity"][0] < 20


def test_no_package_no_grade(tmp_path):
    (tmp_path / "w").mkdir()
    assert grade_widget(tmp_path / "w") is None


def test_every_widget_in_content_is_graded_and_reported():
    grades = grade_widgets(CONTENT, lint=False)
    assert len(grades) >= 15
    assert all(0 <= g.quality <= 100 and g.quality_grade in "ABCDF" for g in grades)
    assert [g.quality for g in grades] == sorted((g.quality for g in grades), reverse=True)
    md = widget_report_markdown(grades)
    assert "| Widget | Version | Quality |" in md and "not run" in md


def test_alias_rules_point_old_slugs_at_the_item(tmp_path):
    published = [({"slug": "ztpf-x"}, {"aliases": ["ztp-x"]}), ({"slug": "other"}, {})]
    rules, problems = alias_rules(published)
    assert problems == []
    assert "/items/ztp-x  /items/ztpf-x  301" in rules
    assert "/downloads/ztp-x/*  /downloads/ztpf-x/:splat  301" in rules


def test_alias_that_clashes_or_is_malformed_is_a_problem():
    _, problems = alias_rules([({"slug": "a"}, {"aliases": ["a"]}), ({"slug": "b"}, {"aliases": ["Bad Slug"]})])
    assert len(problems) == 2


def test_redirect_block_is_replaced_and_hand_lines_kept(tmp_path):
    (tmp_path / "_redirects").write_text("/me/*  /404  200\n")
    write_redirects(tmp_path, ["/items/a  /items/b  301"])
    write_redirects(tmp_path, ["/items/c  /items/d  301"])
    text = (tmp_path / "_redirects").read_text()
    assert text.startswith("/me/*  /404  200\n")
    assert "/items/c  /items/d  301" in text and "/items/a" not in text and text.count("BEGIN item aliases") == 1
    write_redirects(tmp_path, [])
    assert (tmp_path / "_redirects").read_text() == "/me/*  /404  200\n"
