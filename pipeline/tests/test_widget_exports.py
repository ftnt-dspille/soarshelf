import io
import json
import zipfile

import pytest

from soarshelf import package
from soarshelf.build import process_item
from soarshelf.hubindex import HubIndex
from soarshelf.process import process
from soarshelf.submission import intake


HUB = HubIndex(snapshot="", connectors={}, packs={})
META = {"title": "Widget extras", "summary": "A group of widgets", "use_cases": ["utility"], "slug": "extras"}
FORM = {"title": "Widget extras", "summary": "A group of widgets", "useCases": ["utility"], "rightsConfirmed": True}


def bundle(tmp_path, *, extra=None, manifest_name=None):
    contents, entries, files = [], [], {}
    for name in ("widgetA", "widgetB"):
        version = "1.0.0"
        installer = f"{name}-{version}.tgz"
        contents.append({"apiName": name, "name": name})
        entries.append({"name": name, "version": version, "title": name,
                        "install_mode": "tgz", "installer_path": installer})
        widget = {"name": manifest_name or name, "title": name, "version": version, "metadata": {}}
        files["export/widgets/" + installer] = package.build_tgz({
            f"{name}/info.json": json.dumps(widget).encode(), f"{name}/view.html": b"<div>Widget</div>"})
    files["export/info.json"] = json.dumps({"fsrMinCompatibility": "7.4.0", "exported_from": "private-host",
                                             "exported_by": "private-user", "contents": {"widgets": contents}}).encode()
    files["export/widgets/data.json"] = json.dumps(entries).encode()
    files.update(extra or {})
    path = tmp_path / "export.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    return path


def test_widget_export_is_cleaned_and_reviewed(tmp_path):
    result = process(META, bundle(tmp_path), "trusted", HUB)
    assert result.decision == "review"
    assert len(result.review_files) == 4
    assert result.detail["hasCode"]
    assert "Import Wizard" in result.detail["setup"][1]["detail"]
    with zipfile.ZipFile(io.BytesIO(result.download)) as z:
        info = json.loads(z.read("extras/info.json"))
        assert "exported_from" not in info and "exported_by" not in info
        assert len(json.loads(z.read("extras/widgets/data.json"))) == 2


def test_bundle_submission_commits_matching_review_source(tmp_path):
    content = tmp_path / "content"
    content.mkdir()
    result = intake(bundle(tmp_path), FORM, "author", content, HUB, author_id=42)
    assert result.decision == "review"
    item = result.written
    assert (item / "bundle-source/widgetA/widgetA/view.html").is_file()
    rebuilt = process_item(item, {}, HUB)
    assert rebuilt.download == (item / "pack.zip").read_bytes()
    (item / "bundle-source/widgetA/widgetA/view.html").write_text("changed")
    with pytest.raises(SystemExit, match="does not match"):
        process_item(item, {}, HUB)


def test_bundle_rejects_unlisted_files_and_mismatched_installer(tmp_path):
    assert process(META, bundle(tmp_path, extra={"export/unexpected.json": b"{}"}), "new", HUB).decision == "reject"
    assert process(META, bundle(tmp_path, manifest_name="other"), "new", HUB).decision == "reject"


def test_configuration_export_with_playbook_and_widgets(tmp_path, doc):
    path = bundle(tmp_path)
    with zipfile.ZipFile(path) as z:
        files = {name: z.read(name) for name in z.namelist()}
    info = json.loads(files["export/info.json"])
    coll = doc["data"][0]
    info["contents"]["playbooks"] = [{"name": coll["name"]}]
    files["export/info.json"] = json.dumps(info).encode()
    files[f"export/playbooks/{coll['name']}/collection.metadata.json"] = json.dumps(
        {"name": coll["name"], "uuid": coll["uuid"]}).encode()
    for workflow in coll["workflows"]:
        files[f"export/playbooks/{coll['name']}/{workflow['name']}.json"] = json.dumps(
            {**workflow, "@type": "Workflow"}).encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, raw in files.items():
            z.writestr(name, raw)
    result = process(META, path, "new", HUB)
    assert result.decision == "review", [(r.id, r.title) for r in result.checks]
    assert result.detail["playbookCount"] > 0
    assert any("Import Wizard" in s["detail"] for s in result.detail["setup"])
    with zipfile.ZipFile(io.BytesIO(result.download)) as z:
        info = json.loads(z.read("extras/info.json"))
        assert set(info["contents"]) == {"playbooks", "widgets"}
        assert "exported_from" not in info
