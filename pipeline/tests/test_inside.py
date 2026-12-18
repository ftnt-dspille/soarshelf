import json

from soarshelf import inside

ROOT = "export_abc/"


def _pack(**extra):
    mmd = {
        "descriptions": {"singular": "Widget", "plural": "Widgets"},
        "uniqueConstraint": [{"u": {"columns": ["code"]}}],
        "attributes": [
            {"name": "code", "formType": "text", "descriptions": {"singular": "Code"}, "validation": {"required": True}},
            {"name": "state", "formType": "picklist", "descriptions": {"singular": "State"},
             "dataSource": {"model": "picklists", "query": {"filters": [{"field": "listName__name", "value": "Widget State"}]}}},
            {"name": "owner", "formType": "lookup", "descriptions": {"singular": "Owner"}, "dataSource": {"model": "people"}},
        ],
    }
    role = {"name": "Widget Operator", "description": "Works widgets.",
            "modulePermissions": [{"module": "widgets", "canCreate": True, "canRead": True, "canUpdate": False,
                                   "canDelete": False, "canExecute": True}]}
    members = {
        f"{ROOT}info.json": json.dumps({"name": "p", "publisher": "Community", "recordTags": ["A", "B"],
                                        "contents": {"modules": {"widgets": {}}, "picklists": [{"name": "Widget State"}],
                                                     "dashboards": [{"name": "Overview"}]}}).encode(),
        f"{ROOT}modules/widgets/mmd.json": json.dumps(mmd).encode(),
        f"{ROOT}roles/Widget Operator": json.dumps(role).encode(),
        f"{ROOT}playbooks/globalVariables.json": json.dumps([
            {"name": "FMG_Adom", "value": "root", "default_value": "root"},
            {"name": "SN_Api_Token", "value": "hunter2", "default_value": "hunter2"}]).encode(),
    }
    members.update(extra)
    return members


def test_summarizes_modules_fields_roles_and_variables():
    s = inside.summarize(_pack())
    m = s["modules"][0]
    assert (m["apiName"], m["name"], m["stock"], m["unique"]) == ("widgets", "Widgets", False, ["code"])
    by = {f["name"]: f for f in m["fields"]}
    assert by["code"]["unique"] and by["code"]["required"] and by["code"]["kind"] == "Text"
    assert by["state"]["picklist"] == "Widget State" and by["state"]["kind"] == "Picklist"
    assert by["owner"]["links"] == "people"
    assert s["roles"][0]["permissions"][0]["execute"] is True and s["roles"][0]["permissions"][0]["update"] is False
    assert s["recordTags"] == ["A", "B"]
    assert {o["kind"] for o in s["others"]} == {"Picklists", "Dashboards"}


def test_a_credential_looking_variable_shows_no_value():
    v = {x["name"]: x["default"] for x in inside.summarize(_pack())["globalVariables"]}
    assert v == {"FMG_Adom": "root", "SN_Api_Token": ""}


def test_a_builtin_module_is_marked_stock():
    members = _pack()
    members[f"{ROOT}modules/alerts/mmd.json"] = members[f"{ROOT}modules/widgets/mmd.json"]
    assert {m["apiName"]: m["stock"] for m in inside.summarize(members)["modules"]} == {"alerts": True, "widgets": False}


def test_not_a_pack_gives_none():
    assert inside.summarize({"x/readme.md": b"hi"}) is None
    assert inside.summarize({f"{ROOT}info.json": b"{}"}) is None
