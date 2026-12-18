"""`mockpack`: turn any connector into a mock pack, record it, serve it, check it (docs/MOCKS.md).

  mockpack init     <connector>                         create tests/mockpack/pack.json (auth profile, mounts)
  mockpack record   <connector> [--env-file F] [--case op/case]   live, read-only unless the plan allows writes
  mockpack derive   <connector> <case.json>             write a hand-derived case (provenance derived, with a note)
  mockpack import-har <connector> <file.har> --operation O --case C   capture from a browser or proxy
  mockpack export-har <connector> [--out F]             every stored exchange as HAR 1.2
  mockpack check    <connector> | --all                 validate and replay every case through its operation
  mockpack coverage <connector> | --all                 per-operation coverage table
  mockpack serve    <connector>... | --all [--port N]   one server for the packs, with a web view at /_mock/ui

<connector> is any folder holding package/**/info.json (for example content/connectors/<slug>).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .sanitize import LeakError, Sanitizer
from .stubs import (PACK_DIR, coverage, ensure_pack_meta, load_pack, mock_gaps, operation_names, package_top,
                    pack_dir, validate_case, write_case)


def _tops(args: argparse.Namespace) -> list[Path]:
    if getattr(args, "all", False):
        root = args.content / "connectors"
        return [t for d in sorted(root.glob("*/")) if (t := package_top(d)) is not None]
    raws = getattr(args, "connector", None) or []
    if not raws:
        raise SystemExit("name a connector folder, or pass --all")
    out = []
    for raw in raws:
        t = package_top(Path(raw))
        if t is None:
            raise SystemExit(f"{raw}: no package/**/info.json under this folder")
        out.append(t)
    return out


def _scrub(text: str, env: dict[str, str]) -> str:
    for value in env.values():
        if len(value) >= 6:
            text = text.replace(value, "<env>")
    return Sanitizer().text(text)


def cmd_init(args) -> int:
    for top in _tops(args):
        f = ensure_pack_meta(top, top.name, args.profile)
        print(f"pack.json: {f.relative_to(top).as_posix()} (existing files are never changed)")
    return 0


def cmd_record(args) -> int:
    from .record import (RecordMismatch, RecordRefused, forbidden_values, load_env_file, load_plan, record_case,
                         write_mock)
    env = load_env_file(args.env_file) if args.env_file else {}
    terms = [t.strip() for t in args.scrub_file.read_text(encoding="utf-8").splitlines() if t.strip()] \
        if args.scrub_file else []
    failures = 0
    for top in _tops(args):
        plan = load_plan(top, args.plan)
        ensure_pack_meta(top, top.name)
        wanted = set(args.case or [])
        specs = [s for s in plan.get("cases", []) if not wanted or f"{s['operation']}/{s['case']}" in wanted]
        print(f"## {top.name}: {len(specs)} planned case(s)")
        for spec in specs:
            label = f"{spec['operation']}/{spec['case']}"
            if args.dry_run:
                print(f"  plan  {label}  {spec['kind']}/{spec.get('variant', 'normal')}"
                      f"  read_only={spec.get('read_only', True)}")
                continue
            try:
                mock, _ = record_case(top, env, plan, spec, allow_writes=args.allow_writes, scrub_terms=tuple(terms))
                written = write_mock(mock, top, forbidden_values(env, plan))
                n = len(mock["exchanges"])
                print(f"  ok    {label}  {mock['kind']} ({n} exchange{'s' if n != 1 else ''}, {len(written)} stub(s))")
            except (RecordRefused, RecordMismatch, LeakError) as exc:
                failures += 1
                print(f"  FAIL  {label}  {_scrub(str(exc), env)}")
            except Exception as exc:  # a connector crash in a live run is reported, never written
                failures += 1
                print(f"  FAIL  {label}  {type(exc).__name__}: {_scrub(str(exc), env)}")
    return 1 if failures else 0


def cmd_derive(args) -> int:
    top = _tops(args)[0]
    mock = json.loads(args.case_file.read_text(encoding="utf-8"))
    problems = validate_case(mock, operation_names(top))
    if mock.get("provenance") != "derived":
        problems.append("a derived case must say provenance: derived")
    if problems:
        raise SystemExit("\n".join(problems))
    ensure_pack_meta(top, top.name)
    from .sanitize import assert_clean
    written = write_case(top, mock, [])
    print(f"derived {mock['operation']}/{mock['case']}: {len(written)} stub(s) written")
    return 0


def cmd_import_har(args) -> int:
    from .har import entries_to_exchanges
    top = _tops(args)[0]
    har = json.loads(args.har.read_text(encoding="utf-8"))
    san = Sanitizer(keep_public_ips=args.data_class == "public")
    exchanges = entries_to_exchanges(har, san)
    if not exchanges:
        raise SystemExit("the HAR file has no entries")
    last = exchanges[-1]["response"]
    mock = {"format": "mockpack-stub/1", "connector": top.name, "operation": args.operation, "case": args.case,
            "variant": args.variant, "kind": args.kind, "provenance": "recorded", "data_class": args.data_class,
            "source": {"vendor": args.vendor or "imported HAR capture"}, "note": args.note or "",
            "config": {}, "params": {}, "exchanges": exchanges,
            "result": last["body"] if args.kind == "success" and last.get("body_encoding") == "json" else None,
            "error": None}
    ensure_pack_meta(top, top.name)
    written = write_case(top, mock, [])
    print(f"imported {args.operation}/{args.case}: {len(exchanges)} exchange(s), {len(written)} stub(s)")
    return 0


def cmd_export_har(args) -> int:
    from .har import exchanges_to_har
    from .replay import load_pack_dir
    for top in _tops(args):
        pack = load_pack_dir(top)
        doc = exchanges_to_har([(f"{op}/{case}", m.get("exchanges") or [])
                                for (op, case), m in sorted(pack.cases.items())], creator=top.name)
        text = json.dumps(doc, indent=2)
        if args.out:
            args.out.write_text(text + "\n", encoding="utf-8")
            print(f"wrote {args.out} ({len(doc['log']['entries'])} entries)")
        else:
            print(text)
    return 0


def cmd_check(args) -> int:
    from .replay import check_case, load_pack_dir
    bad = 0
    for top in _tops(args):
        pack = load_pack_dir(top)
        ops = operation_names(top)
        problems = list(pack.problems)
        for (op, case), mock in sorted(pack.cases.items()):
            problems.extend(f"{op}/{case}: {e}" for e in validate_case(mock, ops))
        checked = 0
        for (op, case), mock in sorted(pack.cases.items()):
            if validate_case(mock, ops):
                continue
            problems.extend(f"{op}/{case}: {m}" for m in check_case(top, mock, pack))
            checked += 1
        status = "ok" if not problems else "FAIL"
        print(f"[{status}] {top.parent.parent.name if top.name == 'package' else top.name}: "
              f"{len(pack.cases)} case(s), {checked} replayed, {len(problems)} problem(s)")
        for p in problems:
            print(f"    - {p}")
        bad += bool(problems)
    return 1 if bad else 0


def cmd_coverage(args) -> int:
    for top in _tops(args):
        cov = coverage(top)
        print(f"## {top.name}  ({cov['success']}/{cov['ops']} ops with a success mock, "
              f"{cov['error']}/{cov['ops']} with an error-class mock, {cov['points']}/10 points)")
        print("| Operation | Success | Error-class |")
        print("|---|---|---|")
        for op, kinds in cov["per_op"].items():
            print(f"| {op} | {kinds['success'] or 'none'} | {kinds['error'] or 'none'} |")
        for gap in mock_gaps(cov):
            print(f"- {gap}")
        print()
    return 0


def cmd_serve(args) -> int:
    from .replay import serve_forever
    serve_forever(_tops(args), args.port, args.host, args.cert, args.key)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mockpack", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    def conn(sp, many=True):
        if many:
            sp.add_argument("connector", nargs="*", default=[], help="connector folder(s)")
        sp.add_argument("--all", action="store_true", help="every connector under --content")
        sp.add_argument("--content", type=Path, default=Path("content"))

    i = sub.add_parser("init", help="create the pack's pack.json")
    conn(i)
    i.add_argument("--profile", default="none", help="auth profile: none, oauth2, static-bearer, api-key, basic, hmac, session-cookie")
    i.set_defaults(fn=cmd_init)

    r = sub.add_parser("record", help="run the plan's cases against the real vendor and write the stubs")
    conn(r)
    r.add_argument("--env-file", type=Path, default=None, help="KEY=VALUE file for $env: values (never printed or written)")
    r.add_argument("--plan", type=Path, default=None, help="plan JSON (default: tests/mockpack/recording.json)")
    r.add_argument("--case", action="append", help="only this operation/case (repeatable)")
    r.add_argument("--allow-writes", action="store_true", help="permit cases the plan marks read_only false")
    r.add_argument("--scrub-file", type=Path, default=None, help="local-only file of extra literal terms to replace")
    r.add_argument("--dry-run", action="store_true")
    r.set_defaults(fn=cmd_record)

    d = sub.add_parser("derive", help="write a hand-derived case (provenance derived) as stubs")
    d.add_argument("connector", nargs=1)
    d.add_argument("case_file", type=Path)
    d.add_argument("--all", action="store_false")
    d.add_argument("--content", type=Path, default=Path("content"))
    d.set_defaults(fn=cmd_derive)

    h = sub.add_parser("import-har", help="import one HAR capture as one case")
    h.add_argument("connector", nargs=1)
    h.add_argument("har", type=Path)
    h.add_argument("--operation", required=True)
    h.add_argument("--case", required=True)
    h.add_argument("--kind", choices=("success", "error"), default="success")
    h.add_argument("--variant", default="normal")
    h.add_argument("--data-class", choices=("tenant", "public"), default="tenant")
    h.add_argument("--vendor", default=None)
    h.add_argument("--note", default=None)
    h.set_defaults(fn=cmd_import_har)

    e = sub.add_parser("export-har", help="export a pack's stored exchanges as HAR 1.2")
    e.add_argument("connector", nargs=1)
    e.add_argument("--out", type=Path, default=None)
    e.set_defaults(fn=cmd_export_har)

    c = sub.add_parser("check", help="validate and replay every case (offline)")
    conn(c)
    c.set_defaults(fn=cmd_check)

    v = sub.add_parser("coverage", help="per-operation mock coverage")
    conn(v)
    v.set_defaults(fn=cmd_coverage)

    s = sub.add_parser("serve", help="serve one or more packs over HTTP(S) with the web view")
    conn(s)
    s.add_argument("--port", type=int, default=8443)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--cert", type=Path, default=None)
    s.add_argument("--key", type=Path, default=None)
    s.set_defaults(fn=cmd_serve)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
