import json

import yaml

from soarshelf import add as add_mod
from soarshelf.add import _REPO_URL, form_defaults
from soarshelf.package import build_tgz


def test_repo_url_forms():
    assert _REPO_URL.match("https://github.com/o/connector-x").groups() == ("o", "connector-x", None, None)
    assert _REPO_URL.match("https://github.com/o/r.git").groups()[:2] == ("o", "r")
    assert _REPO_URL.match("https://github.com/o/kit/tree/main/widgets-src/w").groups() == ("o", "kit", "main", "widgets-src/w")
    assert not _REPO_URL.match("https://gitlab.com/o/r")


def test_defaults_from_manifests():
    c = form_defaults({"name": "x", "label": "X Tool", "description": "Does x.\nMore.", "version": "1.2.0"})
    assert c == {"title": "X Tool", "summary": "Does x.", "version": "1.2.0"}
    w = form_defaults({"name": "w", "title": "W", "subTitle": "Shows w", "version": "1.0.0", "metadata": {}})
    assert w["title"] == "W" and w["summary"] == "Shows w"
    long = form_defaults({"description": "word " * 60})["summary"]
    assert len(long) <= 160 and long.endswith("word…")
    assert form_defaults({"description": "First one. Second one."})["summary"] == "First one."


def test_dry_run_writes_nothing(tmp_path, monkeypatch):
    content = tmp_path / "content"
    (content / "connectors").mkdir(parents=True)
    (content / "contributors.yaml").write_text("me: {trust: maintainer, id: 7}\n")
    manifest = tmp_path / "info.json"
    manifest.write_text(json.dumps({"name": "my-conn", "label": "Look up assets", "version": "1.0.0",
                                    "description": "Looks up assets.", "configuration": {"fields": []},
                                    "operations": [{"operation": "get", "title": "Get"}]}))
    monkeypatch.setattr(add_mod, "github_identity", lambda: ("me", 7))
    form = {"useCases": ["utility"], "source": "https://github.com/me/my-conn"}
    res, written = add_mod.add(str(manifest), form, content, dry_run=True)
    assert res.decision == "publish" and written is None
    assert not any((content / "connectors").iterdir())
    res, written = add_mod.add(str(manifest), dict(form), content, dry_run=False)
    assert written and (written / "info.json").exists()
    assert "author_id: 7" in (written / "meta.yaml").read_text()


def test_readd_from_source_keeps_the_shelf_s_help_online(tmp_path, monkeypatch):
    """The card #145 flow: a sync re-adds a connector from its repo, whose manifest
    leaves help_online empty, and the shelf's link survives (like fortidast's did not).
    The form is empty: the listing defaults to what the shelf already shows."""
    content = tmp_path / "content"
    (content / "connectors").mkdir(parents=True)
    (content / "contributors.yaml").write_text("me: {trust: maintainer, id: 7}\n")
    manifest = {"name": "my-conn", "label": "Look up assets", "version": "1.0.0",
                "description": "Looks up assets.", "configuration": {"fields": []},
                "operations": [{"operation": "get", "title": "Get"}],
                "help_online": "https://github.com/me/my-conn#readme"}
    pkg = tmp_path / "my-conn_1.0.0.tgz"
    pkg.write_bytes(build_tgz({"my-conn/info.json": json.dumps(manifest).encode(),
                               "my-conn/connector.py": b"print('hi')\n"}))
    monkeypatch.setattr(add_mod, "github_identity", lambda: ("me", 7))
    curated = {"title": "Look up assets in the vault", "summary": "Curated summary for the shelf listing.",
               "description": "A long, curated description.", "useCases": ["utility"], "tags": ["assets"]}
    res, written = add_mod.add(str(pkg), dict(curated), content, dry_run=False)
    assert written and res.decision != "reject"
    # the source repo ships 1.0.1 with help_online empty; a sync re-adds it with no listing flags
    newer = {**manifest, "version": "1.0.1", "help_online": ""}
    pkg2 = tmp_path / "my-conn_1.0.1.tgz"
    pkg2.write_bytes(build_tgz({"my-conn/info.json": json.dumps(newer).encode(),
                                "my-conn/connector.py": b"print('hi')\n"}))
    res2, written2 = add_mod.add(str(pkg2), {}, content, dry_run=False)
    assert res2.update and written2 == written
    kept = json.loads((written2 / "package/my-conn/info.json").read_text())
    assert kept["help_online"] == "https://github.com/me/my-conn#readme" and kept["version"] == "1.0.1"
    after = yaml.safe_load((written2 / "meta.yaml").read_text())
    assert after["title"] == curated["title"] and after["summary"] == curated["summary"]
    assert after["description"] == curated["description"]
    assert after["use_cases"] == curated["useCases"] and after["tags"] == curated["tags"]
