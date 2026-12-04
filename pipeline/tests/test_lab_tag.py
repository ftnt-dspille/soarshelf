from soarshelf.sanitize import sanitize_collections


def test_lab_tag_is_removed_from_collection_names_and_reported():
    doc = {"data": [{"name": "Sample - Thing (lab) 1.0.0", "workflows": []},
                    {"name": "Plain collection", "workflows": []}]}
    out, results = sanitize_collections(doc)
    assert [c["name"] for c in out["data"]] == ["Sample - Thing 1.0.0", "Plain collection"]
    assert any(r.id == "sanitize.collection_name" for r in results)
