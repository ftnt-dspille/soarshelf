"""Arrange helper for the Soarshelf Updates pictures: read or deploy a widget on the box through pyfsr.

Usage (the spec calls it with DOCUBOT_PYFSR_PYTHON; never run by hand against an unknown box):
    python -I pyfsr_widget.py state <widget-name>      -> JSON list of {version, draft, uuid}
    python -I pyfsr_widget.py deploy <package-folder>  -> JSON of the deployed record

The box is the one named by DOCUBOT_FSR_ENV_FILE (the chapter's env file, read by pyfsr; its values are never printed).
"""
import json
import os
import sys

from pyfsr import FortiSOAR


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
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
