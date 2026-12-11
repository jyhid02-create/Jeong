"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import sys

from . import __version__, buildgen, report, targets
from .rules import RULES, SEVERITY_ORDER, catalog_rows
from .scanner import Scanner


def _cmd_init(args) -> int:
    try:
        written = buildgen.init(args.dest, target_key=args.target, name=args.name, force=args.force)
    except (FileExistsError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"created {args.dest} for {targets.get(args.target).name}")
    for rel in written:
        print(f"  + {rel}")
    print("\nnext:")
    print(f"  python3 -m qnxready check {args.dest}")
    print(f"  python3 -m qnxready plan {args.dest}")
    return 0


def _cmd_check(args) -> int:
    result = Scanner(args.path).scan()
    if args.json:
        print(report.json_report(result))
    else:
        print(report.text_report(result, min_severity=args.min_severity,
                                 use_colour=sys.stdout.isatty(), max_items=args.max_items))
    counts = result.counts()
    if args.fail_on:
        floor = SEVERITY_ORDER[args.fail_on]
        if any(SEVERITY_ORDER[f.rule.severity] >= floor for f in result.findings):
            return 1
    if args.md:
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write(report.markdown_report(result))
        if not args.json:
            print(f"\nmarkdown report written to {args.md}")
    return 0


def _cmd_plan(args) -> int:
    script = buildgen.plan(args.dest, args.target)
    if args.print_only:
        print(script)
        return 0
    path = buildgen.write_plan(args.dest, args.target)
    print(f"wrote {path}\n")
    print(script)
    return 0


def _cmd_report(args) -> int:
    result = Scanner(args.path).scan()
    md = report.markdown_report(result)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(md)
        print(f"wrote {args.output}")
    else:
        print(md)
    return 0


def _cmd_rules(args) -> int:
    rows = catalog_rows()
    if args.json:
        import json
        print(json.dumps([r.__dict__ for r in RULES], indent=2, ensure_ascii=False))
        return 0
    print(f"{len(rows)} rules\n")
    print(f"{'id':6s} {'severity':9s} {'category':12s} title")
    for rid, sev, cat, title in rows:
        print(f"{rid:6s} {sev:9s} {cat:12s} {title}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="qnxready",
                                description="Check whether C code is ready for QNX 8.0, "
                                            "and scaffold a project that is.")
    p.add_argument("--version", action="version", version=f"qnxready {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    i = sub.add_parser("init", help="create a QNX 8.0 project skeleton")
    i.add_argument("dest")
    i.add_argument("--target", default=targets.DEFAULT_TARGET, choices=targets.keys())
    i.add_argument("--name", default="heartbeat")
    i.add_argument("--force", action="store_true")
    i.set_defaults(func=_cmd_init)

    c = sub.add_parser("check", help="analyse C sources for QNX readiness")
    c.add_argument("path", nargs="?", default=".")
    c.add_argument("--json", action="store_true")
    c.add_argument("--md", metavar="FILE", help="also write a Markdown report")
    c.add_argument("--min-severity", default="low", choices=list(SEVERITY_ORDER))
    c.add_argument("--fail-on", choices=["high", "medium", "low"],
                   help="exit 1 if a finding at or above this severity exists (CI)")
    c.add_argument("--max-items", type=int, default=40)
    c.set_defaults(func=_cmd_check)

    pl = sub.add_parser("plan", help="write the build + run script for a target")
    pl.add_argument("dest", nargs="?", default=".")
    pl.add_argument("--target", choices=targets.keys())
    pl.add_argument("--print", dest="print_only", action="store_true")
    pl.set_defaults(func=_cmd_plan)

    r = sub.add_parser("report", help="print a Markdown report")
    r.add_argument("path", nargs="?", default=".")
    r.add_argument("-o", "--output")
    r.set_defaults(func=_cmd_report)

    ru = sub.add_parser("rules", help="list the rule catalogue")
    ru.add_argument("--json", action="store_true")
    ru.set_defaults(func=_cmd_rules)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
