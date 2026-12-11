"""Arrange helper for the Soarshelf Updates pictures: read or deploy a widget on the box through pyfsr.

Usage (the spec calls it with DOCUBOT_PYFSR_PYTHON; never run by hand against an unknown box):
    python -I pyfsr_widget.py state <widget-name>      -> JSON list of {version, draft, uuid}
    python -I pyfsr_widget.py deploy <package-folder>  -> JSON of the deployed record
    python -I pyfsr_widget.py byow on|off             -> JSON of the development flags after the write (only widgets changes)
    python -I pyfsr_widget.py connectors on|off       -> JSON of the development flags after the write (only connectors changes)
    python -I pyfsr_widget.py conn-state <name>        -> JSON {version, configs: [{config_id, name}]} (null when not installed)
    python -I pyfsr_widget.py conn-arrange <tgz> <name> <version> <config-name>
                                                       -> install the .tgz unless <name> is at <version>, then make sure a
                                                          configuration <config-name> exists (dummy values: the connector's
                                                          defaults); JSON like conn-state

The box is the one named by DOCUBOT_FSR_ENV_FILE (the chapter's env file, read by pyfsr; its values are never printed).
"""
import json
import os
import sys

from pyfsr import FortiSOAR


def _conn_state(client, name: str):
    # The list's `search` matches the label, not the machine name: page the whole list and match the name.
    hit, page = [], 1
    while page:
        d = client.get("/api/integration/connectors/", params={"page": page, "page_size": 100})
        hit += [r for r in d.get("data", []) if r.get("name") == name]
        page = d.get("nextPage") if d.get("data") else None
    if not hit:
        return None
    if len(hit) > 1:
        raise SystemExit(f"{name} is installed {len(hit)} times ({', '.join(r['version'] for r in hit)}): arrange refuses")
    cfg = client.get("/api/integration/configuration/", params={"connector": hit[0]["id"], "page_size": 100}).get("data", [])
    return {"version": hit[0]["version"], "configs": [{"config_id": c.get("config_id"), "name": c.get("name")} for c in cfg]}


def main(argv: list[str]) -> int:
    client = FortiSOAR.from_env_file(os.environ["DOCUBOT_FSR_ENV_FILE"])
    if len(argv) == 2 and argv[0] == "state":
        rows = [{"version": w.version, "draft": bool(w.draft), "uuid": w.uuid} for w in client.widgets.list(name=argv[1])]
        print(json.dumps(rows))
        return 0
    if len(argv) == 2 and argv[0] == "deploy":
        rec = client.widgets.deploy(argv[1])
        print(json.dumps({"name": rec.name, "version": rec.version, "draft": bool(rec.draft), "published": bool(rec.published)}))
        return 0
    if len(argv) == 2 and argv[0] == "byow" and argv[1] in ("on", "off"):
        client.system_settings.set_development_mode(widgets=(argv[1] == "on"))
        print(json.dumps(client.system_settings.get_development_mode().model_dump()))
        return 0
    if len(argv) == 2 and argv[0] == "connectors" and argv[1] in ("on", "off"):
        client.system_settings.set_development_mode(connectors=(argv[1] == "on"))
        print(json.dumps(client.system_settings.get_development_mode().model_dump()))
        return 0
    if len(argv) == 2 and argv[0] == "conn-state":
        print(json.dumps(_conn_state(client, argv[1])))
        return 0
    if len(argv) == 5 and argv[0] == "conn-arrange":
        tgz, name, version, cfg = argv[1:]
        st = _conn_state(client, name)
        if not st or st["version"] != version:
            # on_existing_version="fail": never let pyfsr install a patch-bumped copy beside the old one.
            client.connectors.install_from_file(tgz, replace=bool(st), wait=True, on_existing_version="error")
            st = _conn_state(client, name)
        if not st or st["version"] != version:
            raise SystemExit(f"{name} is {st and st['version']} after installing {version}")
        if cfg != "-" and cfg not in [c["name"] for c in st["configs"]]:   # "-": no configuration (the connector needs parameters)
            client.connectors.create_configuration(name, {}, name=cfg, version=version, validate=False, autofill=True)
            st = _conn_state(client, name)
        print(json.dumps(st))
        return 0
    if len(argv) == 2 and argv[0] == "remove-widget":
        # Idempotent: removes every widget of that name (the install steps need the item absent).
        ws = client.widgets.list(name=argv[1])
        for w in ws:
            client.widgets.remove(w.uuid)
        print(json.dumps({"removed": len(ws), "left": len(client.widgets.list(name=argv[1]))}))
        return 0
    if len(argv) == 2 and argv[0] == "conn-uninstall":
        # Idempotent: uninstalls the connector when it is installed; prints its state after (null when gone).
        if _conn_state(client, argv[1]) is not None:
            client.connectors.uninstall(argv[1])
        print(json.dumps(_conn_state(client, argv[1])))
        return 0
    if len(argv) == 2 and argv[0] == "pack-uninstall":
        # Idempotent: a pack that is not installed is not an error (pyfsr raises ValueError for it).
        try:
            client.solution_packs.uninstall(argv[1])
            done = True
        except ValueError:
            done = False
        print(json.dumps({"uninstalled": done}))
        return 0
    if len(argv) == 2 and argv[0] == "collection-delete":
        # argv[1] = the name of a playbook in the collection to remove; the whole collection is deleted (hard).
        uuids = sorted({str(p.collection).rstrip("/").rsplit("/", 1)[-1] for p in client.playbooks.list(limit=5000)
                        if str(p.name) == argv[1] and p.collection})
        for u in uuids:
            client.workflow_collections.delete(u, hard=True)
        left = [p for p in client.playbooks.list(limit=5000) if str(p.name) == argv[1]]
        print(json.dumps({"deleted": len(uuids), "playbooks_left": len(left)}))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
