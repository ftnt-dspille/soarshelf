"""Generate the per-item setup checklist from what the checks found."""
from __future__ import annotations

from typing import Any

from .config import CORE_MODULES


def _step(kind: str, title: str, detail: str = "") -> dict[str, str]:
    return {"kind": kind, "title": title, "detail": detail}


def steps(kind: str, connectors: list[dict[str, Any]], packs: list[dict[str, Any]], deps: Any,
          macros: Any, playbooks: list[Any], has_code: bool, meta: dict[str, Any],
          packaged: bool = False, *, widget_bundle: bool = False, configuration_export: bool = False) -> list[dict[str, str]]:
    if widget_bundle and not playbooks:
        return [
            _step("note", "Review what you're installing",
                  "This bundle contains community widgets that run in the platform UI."),
            _step("import", "Import the widgets",
                  "Open **Settings › Import Wizard**, upload the downloaded zip and review the import summary."),
            _step("place-widget", "Add widgets to a page",
                  "Edit a dashboard, report or record view and add the widgets from the widget list."),
        ]
    if kind in ("widget", "connector") and packaged:
        what = "widget" if kind == "widget" else "connector"
        runs = ("Widgets run in the platform's UI with the viewer's session." if kind == "widget"
                else "Connectors run with the platform's privileges.")
        out = [
            _step("note", "Know what you're installing",
                  f"This is community code. A maintainer reviewed it before it was published. {runs}"),
            _step(f"install-{what}", f"Install the {what}",
                  "Upload the downloaded `.tgz` from **Content Hub › Manage**."),
        ]
        out.append(_step("place-widget", "Add it to a page",
                         "Edit a dashboard, report or record view and add the widget from the widget list.")
                   if kind == "widget" else
                   _step("configure-connector", "Add a configuration",
                         "Enter the credentials for your environment and run the health check."))
        return out
    if kind == "widget":
        return [
            _step("note", "Review the source first",
                  f"Read the code at [{meta.get('source')}]({meta.get('source')}) before installing. "
                  "Widgets run in the platform's UI with the viewer's session."),
            _step("install-widget", "Install the widget",
                  "Build the package from the repository, then upload it from **Content Hub › Manage › Widgets**."),
            _step("place-widget", "Add it to a page",
                  "Edit a dashboard, report or record view and add the widget from the widget list."),
        ]
    if kind == "connector":
        return [
            _step("note", "Review the source first",
                  f"Read the code at [{meta.get('source')}]({meta.get('source')}) before installing. "
                  "Connectors run with the platform's privileges."),
            _step("install-connector", "Build and install the connector",
                  "Follow the repository's build instructions, then upload the package from "
                  "**Content Hub › Manage**."),
            _step("configure-connector", "Add a configuration",
                  "Enter the credentials for your environment and run the health check."),
        ]

    out: list[dict[str, str]] = []
    for p in packs:
        if p["hub"] == "available":
            need = f" Use version {p['version']} or later." if p.get("minimum") and p.get("version") else ""
            out.append(_step("install-pack", f"Install the {p['name']} solution pack",
                             "It's on the Content Hub. Install it before this item." + need))
        else:
            out.append(_step("install-pack", f"Get the {p['name']} solution pack",
                             "It isn't on the Content Hub. Check the description for where to find it."))

    # A pack declares its Content Hub connectors, so installing it installs them;
    # only custom ones need a step first, and configuring waits until after the install.
    pack = kind == "solution-pack"
    bundled = [c for c in connectors if pack and c["hub"] != "missing" and c["name"] != "cyops_utilities"]
    configure: list[dict[str, str]] = []
    for c in connectors:
        ops = ", ".join(f"`{o}`" for o in c["operations"])
        ops_note = f" Operations used: {ops}." if ops else ""
        if c in bundled:
            pass
        elif c["hub"] == "missing":
            out.append(_step("install-connector", f"Get the {c['label']} connector",
                             f"**Not on the Content Hub.** You'll need this custom connector "
                             f"(built with {c['version'] or 'an unknown version'}).{ops_note}")
                       | {"connector": c["name"]})   # build.py links it when the connector is published here
        else:
            note = ""
            if c["hub"] == "version-mismatch":
                note = (f" This item was built with {c['version']}; the hub has {c['hubVersion']}. "
                        "Check the operations below exist in the version you install.")
            if c.get("declared"):
                note = (" The item declares it because the calls happen outside its own steps -"
                        " in a playbook it references, or upstream of it.")
            out.append(_step("install-connector", f"Install the {c['label']} connector",
                             f"Find **{c['label']}** on the Content Hub and install it.{note}{ops_note}"))
        (configure if pack else out).append(_step(
            "configure-connector", f"Configure {c['label']} and set a default",
            "Connector configuration links are removed from downloads, so each step uses "
            "the connector's **default** configuration."))

    custom = sorted(m for m in deps.modules if m not in CORE_MODULES)
    if custom:
        out.append(_step("custom-module", "Make sure these modules exist",
                         ", ".join(f"`{m}`" for m in custom)
                         + " aren't core modules. Install the solution pack that provides them, "
                           "or create them in **Module Editor**."))

    names = [m.get("name") for m in macros or [] if isinstance(m, dict) and m.get("name")]
    if names:
        out.append(_step("note", "Set global variables",
                         "Values were cleared from the download. Set: " + ", ".join(f"`{n}`" for n in names)))

    if kind == "solution-pack" and configuration_export:
        out.append(_step("import", "Import the configuration export",
                         "Open **Settings › Import Wizard**, upload the zip and review the import summary."))
        out += configure
    elif kind == "solution-pack":
        with_it = (" Installing it also installs these connectors from the Content Hub: "
                   + ", ".join(f"**{c['label']}**" for c in bundled) + ".") if bundled else ""
        out.append(_step("import", "Upload the solution pack",
                         f"Open **Content Hub › Manage**, upload the zip, then install it.{with_it}"))
        out += configure
    else:
        out.append(_step("import", "Import the playbook collection",
                         "Open **Settings › Import Wizard**, upload the JSON file and review "
                         "the summary before importing."))

    # A playbook can call a playbook that ships with another item; importing this
    # item alone leaves that step pointing at nothing until the other item is in.
    for slug in sorted({r.item for r in deps.resolved_refs}):
        out.append(_step("import", f"Get the {slug} item",
                         "A playbook in this collection calls a playbook that ships with that item. "
                         "Import it from this site and activate the playbook it provides "
                         "before activating this one."))

    if has_code:
        out.append(_step("note", "Read the code steps",
                         "This item contains steps that run code on your platform. Read them before activating."))

    if widget_bundle:
        out.append(_step("place-widget", "Add widgets to a page",
                         "Edit a dashboard, report or record view and add the widgets from the widget list."))

    triggered = sorted({p.name for p in playbooks if getattr(p, "trigger_step", None)})
    out.append(_step("activate", "Review and activate",
                     "Downloads are always **inactive**. Open each playbook, check it suits your "
                     "environment, then activate the ones you want"
                     + (f" ({len(triggered)} playbook{'s' if len(triggered) != 1 else ''})." if triggered else ".")))
    return out
