"""``soarshelf`` command line."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

_ICON = {"pass": "✓", "info": "·", "warn": "!", "block": "✗"}


def _check(args: argparse.Namespace) -> int:
    from .hubindex import hub_index
    from .process import process

    meta = yaml.safe_load(Path(args.meta).read_text()) if args.meta else {
        "title": args.file.stem, "summary": "self-check", "use_cases": ["utility"]}
    if args.content:
        return _check_as_submitted(args, meta)
    meta.setdefault("slug", args.file.stem)
    res = process(meta, args.file, args.trust, hub_index())
    if args.clean_out and res.download is not None:
        args.clean_out.write_bytes(res.download)
        print(f"cleaned file written to {args.clean_out}", file=sys.stderr)
    if args.json:
        detail = {k: v for k, v in res.detail.items() if not k.startswith("_")}
        print(json.dumps({"decision": res.decision, "reasons": res.reasons, "item": detail}, indent=1))
    else:
        for c in res.detail["checks"]:
            loc = f"  [{c['location']}]" if c.get("location") else ""
            print(f" {_ICON[c['severity']]} {c['title']}{loc}")
            if c.get("detail") and c["severity"] != "pass":
                print(f"     {c['detail']}")
        print(f"\nDecision for a '{args.trust}' contributor: {res.decision.upper()}")
        for r in res.reasons:
            print(f"  - {r}")
    return 1 if res.decision == "reject" else 0


def _check_as_submitted(args: argparse.Namespace, meta: dict) -> int:
    """The site's own intake, run on a scratch copy of its content: what an upload would be told, before it is sent.

    Catches what the plain check cannot: a playbook already published under another listing, a slug clash,
    the contributor's trust tier, and the upload form's fields (meta.yaml keys mapped as the form maps them)."""
    import shutil
    import tempfile

    from .hubindex import hub_index
    from .submission import form_from_meta, intake

    author = args.author or str(meta.get("author") or "")
    author_id = args.author_id if args.author_id is not None else meta.get("author_id")
    if not author:
        print("error: give --author <github login> (or an `author:` in the meta.yaml)", file=sys.stderr)
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp) / "content"
        shutil.copytree(args.content, scratch)
        res = intake(args.file, form_from_meta(meta), author, scratch, hub_index(),
                     int(author_id) if author_id is not None else None)
    if args.json:
        print(json.dumps(res.to_dict(), indent=1))
    else:
        for c in res.checks:
            loc = f"  [{c['location']}]" if c.get("location") else ""
            print(f" {_ICON[c['severity']]} {c['title']}{loc}")
            if c.get("detail") and c["severity"] != "pass":
                print(f"     {c['detail']}")
        print(f"\nDecision as the site would give it to '{author}': {res.decision.upper()}")
        for r in res.reasons:
            print(f"  - {r}")
    return 1 if res.decision == "reject" else 0


def _build(args: argparse.Namespace) -> int:
    from .build import build
    return build(args.content, args.out)


def _loadcheck(args: argparse.Namespace) -> int:
    from .loadcheck import run
    return run(args.content, base=args.base, slugs=args.slug, lint=not args.no_lint)


def _grade(args: argparse.Namespace) -> int:
    from .grade import run
    return run(args.content, args.out, as_json=args.json, gate=args.gate,
               min_quality=args.min_quality, min_use_case=args.min_use_case, base=args.base,
               widgets=args.widgets, min_mocks=args.min_mocks)


def _follow(args: argparse.Namespace) -> int:
    """Bring solution packs' bundled widgets and connectors up to their items' current versions."""
    from .hubindex import hub_index
    from .packs import follow

    changes, problems = follow(args.content, hub_index())
    for p in problems:
        print(f"✗ {p}")
    for c in changes:
        mark = "auto" if c.decision == "publish" else "review"
        was = f" (was {c.previous})" if c.previous else " (newly bundled)"
        print(f"· {c.pack}: {c.item} {c.version}{was} [{mark}]")
    if args.report:
        args.report.write_text(json.dumps({"changes": [c.to_dict() for c in changes],
                                           "problems": problems}, indent=1))
    if not changes and not problems:
        print("✓ solution packs are up to date")
    return 1 if problems else 0


def _intake_submission(args: argparse.Namespace) -> int:
    from .submission import intake

    form = json.loads(args.meta.read_text())
    res = intake(args.file, form, args.author, args.content, author_id=args.author_id)
    args.report.write_text(json.dumps(res.to_dict(), indent=1, ensure_ascii=False))
    print(f"{res.decision}: {res.written or 'nothing written'}")
    return 0          # the decision is in the report; a reject is not a pipeline failure


def _add(args: argparse.Namespace) -> int:
    from .add import add

    form = {"title": args.title, "summary": args.summary, "useCases": args.use_case, "tags": args.tag or [],
            "version": args.version, "minVersion": args.min_version,
            "description": args.description.read_text() if args.description else ""}
    if args.source:
        form["source"] = args.source
    if args.enhances:
        form["enhances"] = {"connector": args.enhances,
                            "version": args.enhances_version or "",
                            "changes": args.enhances_changes or ""}
    form = {k: v for k, v in form.items() if v}
    res, written = add(args.src, form, args.content, dry_run=args.dry_run)
    for c in res.checks:
        if c["severity"] != "pass":
            loc = f"  [{c['location']}]" if c.get("location") else ""
            print(f" {_ICON[c['severity']]} {c['title']}{loc}")
            if c.get("detail"):
                print(f"     {c['detail']}")
    print(f"\n{res.decision.upper()}" + "".join(f"\n  - {r}" for r in res.reasons))
    if written:
        print(f"written: {written}  (commit it on a branch and open a pull request)")
    elif args.dry_run and res.decision != "reject":
        print("dry run: nothing written")
    return 1 if res.decision == "reject" else 0


def _pr_body(args: argparse.Namespace) -> int:
    from .submission import pr_body

    print(pr_body(json.loads(args.report.read_text()), args.login, args.id), end="")
    return 0


def _owns(args: argparse.Namespace) -> int:
    """Exit 0 when the item exists and this GitHub account may update it: it uploaded the item,
    or it is one of the item's maintainers (login and id both listed)."""
    import yaml

    from .maintainers import is_maintainer

    meta_path = args.item / "meta.yaml"
    if not meta_path.is_file():
        return 1
    meta = yaml.safe_load(meta_path.read_text()) or {}
    uploader = (str(meta.get("author") or "").lower() == args.login.lower()
                and isinstance(meta.get("author_id"), int) and meta["author_id"] == args.id)
    return 0 if uploader or is_maintainer(meta, args.login, args.id) else 1


def _verify_authors(args: argparse.Namespace) -> int:
    from .authors import git_reader, verify

    # NUL-separated (`git diff -z`): git would otherwise quote and escape
    # unusual path names, and a mangled path could slip past the gate.
    changed = [p for p in sys.stdin.buffer.read().decode("utf-8", "surrogateescape").split("\0") if p]
    bots = {b for b in (args.bot or []) if b}
    errors = verify(changed, args.pr_author, bots, args.repo,
                    base=git_reader(args.repo, args.base), head=git_reader(args.repo, args.head),
                    pr_author_id=args.pr_author_id)
    for e in errors:
        print(f"✗ {e}")
    if not errors:
        print(f"✓ all changed items are credited to {args.pr_author}")
    return 1 if errors else 0


def _pack_base(dirname: str) -> str:
    """'sOARFramework-3.4.0' -> 'sOARFramework'; a name without a version is returned as is."""
    base, _, ver = dirname.rpartition("-")
    return base if base and ver[:1].isdigit() else dirname


def _hub_index(args: argparse.Namespace) -> int:
    from .hubindex import DATA_DIR, FINGERPRINTS, HUB_INDEX, build_fingerprints, build_hub_index, fetch_catalog

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    hub = build_hub_index(fetch_catalog(args.catalog) if args.catalog else fetch_catalog())
    HUB_INDEX.write_text(json.dumps(hub, indent=1, ensure_ascii=False) + "\n")
    print(f"hub index: {len(hub['connectors'])} connectors, {len(hub['solutionPacks'])} packs, {len(hub['widgets'])} widgets -> {HUB_INDEX}")
    if args.packs_dir:
        # Only packs the Content Hub catalog lists: a local packs folder also
        # holds your own and modified packs, which must not count as official.
        dirs = [p for p in args.packs_dir.iterdir() if p.is_dir() and not p.name.startswith("_")]
        packs = [p for p in dirs if _pack_base(p.name) in hub["solutionPacks"]]
        skipped = sorted(p.name for p in dirs if p not in packs)
        if skipped:
            print(f"skipped {len(skipped)} packs not in the catalog: {', '.join(skipped)}")
        fp = build_fingerprints(packs)
        FINGERPRINTS.write_text(json.dumps(fp, indent=1) + "\n")
        print(f"fingerprints: {len(fp['uuids'])} uuids, {len(fp['structures'])} structures from {len(packs)} packs")
    return 0


def _pack_playbooks(args: argparse.Namespace) -> int:
    from .hubindex import PACK_PLAYBOOKS, HubIndex, pack_playbooks_from_zip

    hub = HubIndex.load()
    if args.pack not in hub.packs:
        print(f"error: {args.pack} is not a solution pack on the Content Hub snapshot", file=sys.stderr)
        return 2
    got = pack_playbooks_from_zip(args.zip)
    if not got["playbooks"]:
        print(f"error: no playbooks found in {args.zip}", file=sys.stderr)
        return 2
    if got["version"] and got["version"] != hub.packs[args.pack].get("version"):
        print(f"note: the zip is {got['version']}; the hub snapshot lists "
              f"{hub.packs[args.pack].get('version')} for {args.pack}", file=sys.stderr)
    data = json.loads(PACK_PLAYBOOKS.read_text()) if PACK_PLAYBOOKS.exists() else {}
    data[args.pack] = {"version": got["version"], "playbooks": got["playbooks"]}
    PACK_PLAYBOOKS.write_text(json.dumps(dict(sorted(data.items())), indent=1) + "\n")
    print(f"{args.pack} {got['version']}: {len(got['playbooks'])} playbooks -> {PACK_PLAYBOOKS}")
    return 0


def _hub_icons(args: argparse.Namespace) -> int:
    from .hubindex import ICON_DIR, hub_icons, orphan_icons

    if args.check and not args.index:
        print("--check needs --index", file=sys.stderr)
        return 2
    if args.check:                        # no network: only compare the folder with the site
        names = {c["name"] for c in json.loads(args.index.read_text())["connectors"]}
        left = orphan_icons(names)
        if left:
            print(f"error: icons no item uses any more (delete them with the change that dropped the item): "
                  f"{', '.join(f'{ICON_DIR.name}/{n}' for n in left)}", file=sys.stderr)
            return 1
        print("hub icons: none left over")
        return 0
    if args.index:
        names = {c["name"] for c in json.loads(args.index.read_text())["connectors"]}
    else:                                 # --all: every connector the snapshot knows
        from .hubindex import HubIndex
        names = set(HubIndex.load().connectors)
    if not names:
        print("no connectors to fetch icons for", file=sys.stderr)
        return 2
    report = hub_icons(names, prune=not args.no_prune)
    parts = [f"{report['kept']} kept", f"{report['written']} written", f"{report['removed']} removed"]
    if report["failed"]:
        parts.append(f"{len(report['failed'])} failed: {', '.join(report['failed'][:10])}")
        if len(report["failed"]) > 10:
            parts.append(f"and {len(report['failed']) - 10} more")
    print(f"hub icons: {', '.join(parts)} -> {ICON_DIR}")
    if report["no-icon"]:
        missing = ", ".join(report["no-icon"][:10])
        if len(report["no-icon"]) > 10:
            missing += f" and {len(report['no-icon']) - 10} more"
        print(f"note: no hub icon for: {missing}")
    return 0


def _test_live(args: argparse.Namespace) -> int:
    from . import verify

    item = next((d for d in sorted(args.content.glob(f"*/{args.slug}")) if (d / "meta.yaml").exists()), None)
    if item is None:
        print(f"no item {args.slug!r} under {args.content}", file=sys.stderr)
        return 2
    try:
        entry = verify.run(item, instance=args.instance, playbooks=args.run or [], calls=args.call or [], on_record=args.on_record,
                           expect=dict(e.split("=", 1) for e in args.expect or []),
                           inputs=json.loads(args.inputs or "{}"), answers=json.loads(args.answers or "{}"),
                           timeout=args.timeout, keep=args.keep)
    except verify.VerifyError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 1
    if args.record:
        verify.record(item, entry, args.notes or "")
    return 0


def _yaml(args: argparse.Namespace) -> int:
    from . import review_yaml

    stale = review_yaml.sync_item(args.item, args.check) if args.item else review_yaml.sync_content(args.content, args.check)
    for rel in stale:
        print(f"{'out of date' if args.check else 'wrote'}: {rel}")
    if args.check and stale:
        print("\nRun `soarshelf yaml` and commit the result.")
        return 1
    return 0


def _login(args: argparse.Namespace) -> int:
    from .upload_client import run_login
    return run_login(args.site, open_browser=not args.no_browser)


def _whoami(args: argparse.Namespace) -> int:
    from .upload_client import run_whoami
    return run_whoami(args.site)


def _logout(args: argparse.Namespace) -> int:
    from .upload_client import run_logout
    return run_logout(args.site)


def _submit(args: argparse.Namespace) -> int:
    from .upload_client import run_submit
    return run_submit(args.file, args.meta, args.site, item=args.item, version=args.version, changes=args.changes)


def _drift(args: argparse.Namespace) -> int:
    from .drift import check

    rows = check(Path(args.content))
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        show = [r for r in rows if args.all or r["state"] != "ok"]
        for r in sorted(show, key=lambda r: (r["state"], r["item"])):
            print(f'{r["state"]:<10} {r["item"]:<55} shelf {r["shelf"]:<8} latest {r["latest"] or "-":<8} tag {r["tag"] or "-":<8} {r["source"]}')
        print(f'{sum(r["state"] == "behind" for r in rows)} behind, {len(rows)} checked')
    return 1 if any(r["state"] == "behind" for r in rows) else 0


def _review_changes(a: argparse.Namespace) -> int:
    from .review import changes
    a.out.write_text(json.dumps(changes(a.old, a.new), ensure_ascii=False), encoding="utf-8")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="soarshelf", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("check", help="run every check on a file, as the site would")
    c.add_argument("file", type=Path)
    c.add_argument("--meta", type=Path, help="meta.yaml for the listing (optional)")
    c.add_argument("--trust", default="new", choices=["new", "contributor", "trusted", "maintainer"])
    c.add_argument("--json", action="store_true")
    c.add_argument("--content", type=Path,
                   help="the site's content/ folder: run the real upload intake against a scratch copy of it "
                        "(already-published playbooks, slug clashes, your trust tier, the form's fields)")
    c.add_argument("--author", help="with --content: your GitHub login (default: author in the meta.yaml)")
    c.add_argument("--author-id", type=int, help="with --content: your numeric GitHub id (default: author_id in the meta.yaml)")
    c.add_argument("--clean-out", type=Path, help="write the sanitized file (what gets published) here")
    c.set_defaults(fn=_check)

    y = sub.add_parser("yaml", help="write the readable YAML review view of each playbook (--check: fail if stale)")
    y.add_argument("--content", type=Path, default=Path("content"))
    y.add_argument("--item", type=Path, help="only this item folder (content/<kind>/<slug>)")
    y.add_argument("--check", action="store_true", help="change nothing; exit 1 if any file is out of date")
    y.set_defaults(fn=_yaml)

    b = sub.add_parser("build", help="build site data from content/")
    b.add_argument("--content", type=Path, default=Path("content"))
    b.add_argument("--out", type=Path, default=Path("site/static"))
    b.set_defaults(fn=_build)

    i = sub.add_parser("intake-submission", help="check an upload and add it to content/ (submission Action)")
    i.add_argument("--file", type=Path, required=True)
    i.add_argument("--meta", type=Path, required=True, help="SubmissionMeta JSON from the upload form")
    i.add_argument("--author", required=True, help="authenticated GitHub login of the uploader")
    i.add_argument("--author-id", type=int, required=True, help="numeric GitHub id of the uploader")
    i.add_argument("--content", type=Path, default=Path("content"))
    i.add_argument("--report", type=Path, required=True, help="where to write the JSON report")
    i.set_defaults(fn=_intake_submission)

    a = sub.add_parser("add", help="add your own item to content/ from a file or GitHub repo (maintainers)")
    a.add_argument("src", help="playbook .json, pack .zip, info.json, or https://github.com/OWNER/REPO[/tree/BRANCH/PATH]")
    a.add_argument("--title", help="defaults to the manifest's label/title")
    a.add_argument("--summary", help="defaults to the manifest's description")
    a.add_argument("--use-case", action="append",
                   help="repeatable, 1 to 3 (a re-add defaults to the item's current use cases)")
    a.add_argument("--tag", action="append")
    a.add_argument("--description", type=Path, help="markdown file for the long description")
    a.add_argument("--source", help="source repository URL (set automatically for a GitHub URL)")
    a.add_argument("--version")
    a.add_argument("--min-version")
    a.add_argument("--enhances", help="Content Hub connector name this fork enhances: makes the listing an "
                                     "enhanced fork that links the original and shows what changed")
    a.add_argument("--enhances-version", help="the Content Hub version the fork was branched from")
    a.add_argument("--enhances-changes", help="one or two lines on what the fork changes")
    a.add_argument("--content", type=Path, default=Path("content"))
    a.add_argument("--dry-run", action="store_true", help="run every check, write nothing")
    a.set_defaults(fn=_add)

    b2 = sub.add_parser("pr-body", help="markdown body for a submission PR (submission Action)")
    b2.add_argument("--report", type=Path, required=True)
    b2.add_argument("--login", required=True)
    b2.add_argument("--id", required=True)
    b2.set_defaults(fn=_pr_body)

    o = sub.add_parser("owns", help="exit 0 if this account uploaded the item or maintains it (submission Action)")
    o.add_argument("--item", type=Path, required=True)
    o.add_argument("--login", required=True)
    o.add_argument("--id", type=int, required=True)
    o.set_defaults(fn=_owns)

    v = sub.add_parser("verify-authors", help="PR gate: changed items must be credited to the PR author")
    v.add_argument("--pr-author", required=True)
    v.add_argument("--pr-author-id", type=int, required=True, help="numeric GitHub id of the PR author")
    v.add_argument("--repo", type=Path, default=Path("."), help="checkout of the BASE branch")
    v.add_argument("--base", required=True, help="base commit")
    v.add_argument("--head", required=True, help="PR head commit (read with git show, never checked out)")
    v.add_argument("--bot", action="append", help="login allowed to change any item (repeatable)")
    v.set_defaults(fn=_verify_authors)

    h = sub.add_parser("hub-index", help="regenerate the Content Hub snapshot (maintainers)")
    h.add_argument("--catalog", default=None, help="content-hub.json URL or file (default: the public catalog)")
    h.add_argument("--packs-dir", type=Path, help="unpacked official solution packs, for fingerprints")
    h.set_defaults(fn=_hub_index)

    dr = sub.add_parser("drift", help="list connectors and widgets whose source repo has a newer version than the shelf")
    dr.add_argument("--content", default="content", help="content folder (default: content)")
    dr.add_argument("--all", action="store_true", help="also list items that are up to date")
    dr.add_argument("--json", action="store_true", help="print JSON rows")
    dr.set_defaults(fn=_drift)

    pp = sub.add_parser("pack-playbooks", help="record an official pack's playbook UUIDs from its zip (maintainers)")
    pp.add_argument("--zip", type=Path, required=True, help="the official solution pack .zip")
    pp.add_argument("--pack", required=True, help="the pack's name on the Content Hub, e.g. fortiManagerZTPFlow")
    pp.set_defaults(fn=_pack_playbooks)

    gi = sub.add_parser("hub-icons", help="download and clean the Content Hub connector icons (maintainers)")
    mode = gi.add_mutually_exclusive_group(required=True)
    mode.add_argument("--index", type=Path,
                      help="a built site index.json: fetch icons for the connectors it references")
    mode.add_argument("--all", action="store_true", help="every connector in the snapshot")
    gi.add_argument("--check", action="store_true",
                    help="with --index: fail if the icon folder holds icons no item uses (no download)")
    gi.add_argument("--no-prune", action="store_true",
                    help="never delete icons (the weekly refresh: removals belong with the content change)")
    gi.set_defaults(fn=_hub_icons)

    t = sub.add_parser("test-live", help="import (and run) an item on a live FortiSOAR; --record saves the result")
    t.add_argument("slug")
    t.add_argument("--instance", help="pyfsr instance alias (~/.pyfsr/instances.toml); default instance if omitted")
    t.add_argument("--run", action="append", metavar="PLAYBOOK", help="run this playbook to completion (repeatable)")
    t.add_argument("--call", action="append", metavar="PLAYBOOK",
                   help="run a referenced playbook from a scratch caller, with its --inputs as arguments")
    t.add_argument("--on-record", metavar="MODULE/UUID",
                   help="run --run playbooks and --call callers on this existing record")
    t.add_argument("--expect", action="append", metavar="KEY=VALUE",
                   help="the playbook's final result must have this value (repeatable)")
    t.add_argument("--inputs", help='JSON {"playbook name": {input: value}}')
    t.add_argument("--answers", help="JSON answers for manual input prompts, by title or variable name")
    t.add_argument("--timeout", type=float, default=180)
    t.add_argument("--keep", action="store_true", help="leave the scratch copy on the box")
    t.add_argument("--record", action="store_true", help="write the result to the item's meta.yaml")
    t.add_argument("--notes", help="short public note for the record (no hosts or dates)")
    t.add_argument("--content", type=Path, default=Path("content"))
    t.set_defaults(fn=_test_live)

    g = sub.add_parser("grade", help="grade published connectors (quality + use-case fitness) or, with --widgets, widgets (see docs/RUBRIC.md)")
    g.add_argument("--content", type=Path, default=Path("content"))
    g.add_argument("--out", type=Path, default=None, help="write the markdown report here (e.g. docs/connector-grades.md)")
    g.add_argument("--json", action="store_true", help="emit JSON instead of the markdown table")
    g.add_argument("--gate", action="store_true", help="exit non-zero if a checked connector is below the floor")
    g.add_argument("--min-quality", type=int, default=70, help="minimum Quality score to pass the gate (default 70 = B)")
    g.add_argument("--min-use-case", type=int, default=70, help="minimum Use-case score to pass the gate (default 70 = B)")
    g.add_argument("--base", default=None, help="git ref: gate only connectors changed since it (e.g. origin/main). Omit to gate every connector.")
    g.add_argument("--widgets", action="store_true", help="grade widgets (quality, see docs/RUBRIC.md#widgets) instead of connectors; reports only, no gate")
    g.add_argument("--min-mocks", type=int, default=0, metavar="PCT", help="with --gate: changed connectors need a success response mock for at least PCT percent of operations (default 0 = off; see docs/RUBRIC.md)")
    g.set_defaults(fn=_grade)

    fo = sub.add_parser("follow", help="bring solution packs' bundled widgets/connectors to their latest version (writes pack.zip, bumps the pack)")
    fo.add_argument("--content", type=Path, default=Path("content"))
    fo.add_argument("--report", type=Path, default=None, help="write what changed as JSON (for the pull request)")
    fo.set_defaults(fn=_follow)

    lc = sub.add_parser("loadcheck", help="static connector check: lint errors, byte-compile, and import in a FortiSOAR-like environment")
    lc.add_argument("--content", type=Path, default=Path("content"))
    lc.add_argument("--base", default=None, help="git ref: check only connectors changed since it (e.g. origin/main)")
    lc.add_argument("--slug", action="append", default=None, help="check only this connector slug (repeatable)")
    lc.add_argument("--no-lint", action="store_true", help="skip the fsr-playbooks connector lint")
    lc.set_defaults(fn=_loadcheck)

    lg = sub.add_parser("login", help="sign in with GitHub on the site (browser) and store an upload token")
    lg.add_argument("--site", help="site URL (default: $SOARSHELF_SITE or the public site)")
    lg.add_argument("--no-browser", action="store_true", help="print the sign-in link instead of opening a browser")
    lg.set_defaults(fn=_login)

    wh = sub.add_parser("whoami", help="show the signed-in account, its upload limits and token expiry")
    wh.add_argument("--site", help="site URL (default: $SOARSHELF_SITE or the public site)")
    wh.set_defaults(fn=_whoami)

    lo = sub.add_parser("logout", help="revoke the stored token on the site and forget it on this machine")
    lo.add_argument("--site", help="site URL (default: $SOARSHELF_SITE or the public site)")
    lo.set_defaults(fn=_logout)

    sb = sub.add_parser("submit", help="upload a playbook .json, connector or widget .tgz, or solution pack .zip "
                                       "(--item <slug> updates an item already on the site)")
    sb.add_argument("file", type=Path, help="the playbook .json, connector or widget .tgz, or solution-pack .zip")
    sb.add_argument("--item", help="slug of the item this file updates: keeps its listing, sets the new version")
    sb.add_argument("--version", help="with --item: the new version (default: the package's own, else a patch bump)")
    sb.add_argument("--changes", help="with --item: the changelog line")
    sb.add_argument("--meta", type=Path, help="a new item's listing: the meta.yaml you use with `check --meta`, or the upload form as a JSON object")
    sb.add_argument("--site", help="site URL (default: $SOARSHELF_SITE or the public site)")
    sb.set_defaults(fn=_submit)

    from . import catalog, publish
    catalog.add_parser(sub)
    publish.add_parser(sub)

    rv = sub.add_parser("review-changes", help="what an upload changes, as JSON for the review page")
    rv.add_argument("--old", type=Path, help="the published item folder, when there is one")
    rv.add_argument("--new", type=Path, required=True)
    rv.add_argument("--out", type=Path, required=True)
    rv.set_defaults(fn=_review_changes)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
