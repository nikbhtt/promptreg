"""promptreg command line.

Exit codes: 0 = fine, 1 = problems found (lint errors, changed prompts,
render errors), 2 = bad usage or a malformed registry.
"""
from __future__ import annotations

import argparse
import json
import sys

from .diff import compare_versions
from .registry import Registry, RegistryError, RenderError
from .snapshot import check, markdown_report, update_snapshots
from .tokens import estimate_tokens


def _values(args) -> dict:
    values = {}
    if args.vars:
        with open(args.vars, encoding="utf-8") as fh:
            values.update(json.load(fh))
    for item in args.set or []:
        if "=" not in item:
            raise RegistryError(f"--set needs key=value, got '{item}'")
        k, v = item.split("=", 1)
        try:
            values[k] = json.loads(v)
        except json.JSONDecodeError:
            values[k] = v
    return values


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="promptreg", description=__doc__.splitlines()[0])
    p.add_argument("--root", default=".", help="registry folder (holds prompts/)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list prompts and versions")
    sub.add_parser("lint", help="check schemas, variables, cases and token budgets")
    r = sub.add_parser("render", help="render a prompt")
    r.add_argument("name")
    r.add_argument("--version", type=int)
    r.add_argument("--vars", help="JSON file of variable values")
    r.add_argument("--set", action="append", help="key=value (value parsed as JSON if it can be)")
    c = sub.add_parser("check", help="compare renders with golden snapshots (use in CI)")
    c.add_argument("--report", help="write a markdown report here")
    sub.add_parser("snapshot", help="accept current renders as the new goldens and lock versions")
    d = sub.add_parser("diff", help="compare two versions of a prompt on its cases")
    d.add_argument("name")
    d.add_argument("a", type=int)
    d.add_argument("b", type=int)
    args = p.parse_args(argv)

    try:
        reg = Registry(args.root)
        if args.cmd == "list":
            for name in reg.names():
                vs = reg.versions(name)
                desc = reg.get(name).meta.get("description", "")
                print(f"{name}: v{', v'.join(map(str, vs))}  (latest v{vs[-1]}) {desc}")
            return 0
        if args.cmd == "lint":
            findings = reg.lint()
            for level, where, msg in findings:
                print(f"{level.upper():7} {where}: {msg}")
            errors = sum(1 for f in findings if f[0] == "error")
            print(f"{errors} error(s), {len(findings) - errors} warning(s)")
            return 1 if errors else 0
        if args.cmd == "render":
            try:
                text = reg.render(args.name, _values(args), args.version)
            except RenderError as exc:
                for e in exc.errors:
                    print(f"error: {e}", file=sys.stderr)
                return 1
            sys.stdout.write(text)
            print(f"\n[~{estimate_tokens(text)} tokens]", file=sys.stderr)
            return 0
        if args.cmd == "check":
            res = check(reg)
            report = markdown_report(res)
            if args.report:
                with open(args.report, "w", encoding="utf-8") as fh:
                    fh.write(report)
            print(report, end="")
            return 0 if res.ok else 1
        if args.cmd == "snapshot":
            try:
                stats = update_snapshots(reg)
            except ValueError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 1
            print(f"snapshots written: {stats['written']}, removed: {stats['removed']}; lock updated")
            return 0
        if args.cmd == "diff":
            reg.get(args.name, args.a), reg.get(args.name, args.b)
            rows = compare_versions(reg, args.name, args.a, args.b)
            changed = 0
            for row in rows:
                errs = [f"v{v}: {row[k]}" for v in (args.a, args.b) if (k := f"v{v}_error") in row]
                if errs:
                    print(f"== {row['case']}: rejected ({'; '.join(errs)})")
                elif row["changed"]:
                    a, b = row["tokens"]
                    print(f"== {row['case']}: changed (~{a} -> ~{b} tokens)")
                    print(row["diff"], end="")
                else:
                    print(f"== {row['case']}: same")
                changed += row["changed"]
            print(f"{changed} of {len(rows)} case(s) differ")
            return 0
    except RegistryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
