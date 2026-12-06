"""Command line: demo, analyze, check, report, policy, rules."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from cold_chain import __version__
from cold_chain.analysis import Analysis, analyze
from cold_chain.demo import write_demo
from cold_chain.html_report import to_html
from cold_chain.loader import InputError, load
from cold_chain.policy import POLICY_TOML, Policy, PolicyError, load_policy, parse_as_of
from cold_chain.reports import findings_csv, to_json, to_text
from cold_chain.rules import RULES

OUTPUTS = {"report.html": to_html, "report.json": to_json, "report.txt": to_text,
           "findings.csv": findings_csv}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cold-chain", description="Cold-chain temperature logger "
                                "review: a review queue of excursions, MKT and logger checks.")
    p.add_argument("--version", action="version", version=f"cold-chain {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("folder", help="a folder with units.csv, shipments.csv, calibration.csv "
                        "and loggers/<serial>.csv")
        sp.add_argument("--policy", help="policy TOML (default: the folder's policy.toml, "
                        "else the built-in policy)")
        sp.add_argument("--as-of", help="export time with its UTC offset, such as "
                        "2026-07-27T09:00-04:00 (overrides the policy)")

    d = sub.add_parser("demo", help="write the synthetic inputs and every output")
    d.add_argument("folder")
    d.add_argument("--inputs-only", action="store_true")
    d.add_argument("--seed", type=int, default=None, help="generator seed (default: the "
                   "committed demo's)")
    a = sub.add_parser("analyze", help="write report.html, report.json, report.txt and "
                       "findings.csv")
    common(a)
    a.add_argument("-o", "--out", help="output folder (default: <folder>/out)")
    c = sub.add_parser("check", help="list findings as CSV, exit 1 if any data error")
    common(c)
    c.add_argument("-o", "--output", help="write to this file instead of stdout")
    c.add_argument("--rule", help="only this rule, such as CC001 or DQ002")
    c.add_argument("--unit", help="only this unit or lane, such as FR-1")
    r = sub.add_parser("report", help="one report to stdout or a file")
    common(r)
    r.add_argument("-o", "--output", help="write to this file instead of stdout")
    r.add_argument("--format", choices=["text", "json", "html", "csv"], default="text")
    po = sub.add_parser("policy", help="print the built-in example policy")
    po.add_argument("-o", "--output")
    sub.add_parser("rules", help="list the review rules and data-quality rules")
    return p


def _emit(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


def _policy(args: argparse.Namespace) -> Policy:
    path = args.policy
    if path is None and (Path(args.folder) / "policy.toml").is_file():
        path = Path(args.folder) / "policy.toml"
    pol = load_policy(path)
    if args.as_of:
        pol = replace(pol, as_of=parse_as_of(args.as_of))
    return pol


def _analysis(args: argparse.Namespace) -> Analysis:
    return analyze(load(args.folder), _policy(args))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "demo":
            kw = {} if args.seed is None else {"seed": args.seed}
            files = write_demo(args.folder, args.inputs_only, **kw)
            print(f"wrote {len(files)} files under {args.folder}")
            return 0
        if args.cmd == "policy":
            _emit(POLICY_TOML, args.output)
            return 0
        if args.cmd == "rules":
            for x in RULES.values():
                print(f"{x.id}  {x.area:<9} {x.title}")
            return 0
        if args.cmd == "check" and args.rule and args.rule.upper() not in RULES:
            print(f"error: unknown rule {args.rule}", file=sys.stderr)
            return 2
        an = _analysis(args)
        if args.cmd == "analyze":
            out = Path(args.out) if args.out else Path(args.folder) / "out"
            out.mkdir(parents=True, exist_ok=True)
            for name, fn in OUTPUTS.items():
                (out / name).write_text(fn(an), encoding="utf-8", newline="\n")
            print(f"wrote {len(OUTPUTS)} files under {out}: {an.totals['findings']} findings, "
                  f"{an.totals['data_issues']} data errors")
            return 0
        if args.cmd == "check":
            names = set(an.inputs.units) | {f.unit for f in an.findings}
            if args.unit and args.unit not in names:
                print(f"error: unknown unit {args.unit}", file=sys.stderr)
                return 2
            units = {u.logger: u.id for u in an.inputs.storage}
            if args.rule:
                rid = args.rule.upper()
                an.inputs.issues[:] = [i for i in an.inputs.issues if i.rule == rid]
                an.findings[:] = [f for f in an.findings if f.rule == rid]
            if args.unit:
                an.inputs.issues[:] = [i for i in an.inputs.issues
                                       if units.get(i.logger, i.logger) == args.unit]
                an.findings[:] = [f for f in an.findings if f.unit == args.unit]
            _emit(findings_csv(an), args.output)
            return 1 if an.inputs.issues else 0
        fmt = args.format
        out_text = {"html": to_html, "json": to_json, "csv": findings_csv}.get(fmt, to_text)(an)
        _emit(out_text, args.output)
        return 0
    except (InputError, PolicyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
