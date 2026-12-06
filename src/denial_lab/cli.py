"""Command line: denial-lab report | flags | worklist | claims | demo."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

from denial_lab import __version__
from denial_lab.analysis import Analysis, analyze
from denial_lab.demo import SEED, write_demo
from denial_lab.html_report import to_html
from denial_lab.loader import InputError, load_dataset, parse_date_strict
from denial_lab.quality import RULES
from denial_lab.reports import (
    aging_csv,
    carc_summary_csv,
    claims_csv,
    flag_dict,
    flags_csv,
    flags_text,
    payer_summary_csv,
    to_json,
    to_text,
    underpayments_csv,
    worklist_csv,
    worklist_dict,
)


def _write(text: str, out: str | None) -> None:
    if out:
        Path(out).write_bytes(text.encode("utf-8"))
    else:
        sys.stdout.write(text)


def _analysis(args: argparse.Namespace) -> Analysis:
    ds = load_dataset(args.data_dir, args.policy)
    pol = ds.policy
    top = getattr(args, "top", None)
    if top is not None:
        if top < 1:
            raise InputError("--top must be at least 1")
        pol = replace(pol, top_n=top)
    as_of = parse_date_strict(args.as_of, "--as-of") if args.as_of else None
    return analyze(replace(ds, policy=pol), as_of or pol.as_of or date.today())


def cmd_report(args: argparse.Namespace) -> int:
    an = _analysis(args)
    text = {
        "json": lambda: to_json(an),
        "csv": lambda: payer_summary_csv(an),
        "html": lambda: to_html(an),
        "text": lambda: to_text(an, args.limit or None),
    }[args.format]()
    _write(text, args.out)
    return 0


def cmd_flags(args: argparse.Namespace) -> int:
    an = _analysis(args)
    flags = [f for f in an.flags if not args.rule or f.rule == args.rule.upper()]
    if args.format == "csv":
        text = flags_csv(flags)
    elif args.format == "json":
        text = json.dumps([flag_dict(f) for f in flags], indent=2) + "\n"
    else:
        text = flags_text(flags)
    _write(text, args.out)
    return 0


def cmd_worklist(args: argparse.Namespace) -> int:
    an = _analysis(args)
    if args.format == "json":
        text = json.dumps([worklist_dict(w) for w in an.worklist], indent=2) + "\n"
    else:
        text = worklist_csv(an)
    _write(text, args.out)
    return 0


def cmd_claims(args: argparse.Namespace) -> int:
    _write(claims_csv(_analysis(args)), args.out)
    return 0


def write_outputs(data_dir: Path, out_dir: Path) -> list[Path]:
    """Analyze data_dir and write every report format into out_dir."""
    ds = load_dataset(data_dir)
    an = analyze(ds, ds.policy.as_of or date.today())
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {
        "report.txt": to_text(an),
        "report.json": to_json(an),
        "payer_summary.csv": payer_summary_csv(an),
        "carc_summary.csv": carc_summary_csv(an),
        "worklist.csv": worklist_csv(an),
        "aging.csv": aging_csv(an),
        "underpayments.csv": underpayments_csv(an),
        "flags.csv": flags_csv(an.flags),
        "claims_normalized.csv": claims_csv(an),
        "report.html": to_html(an),
    }
    paths = []
    for name, text in files.items():
        p = out_dir / name
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths


def cmd_demo(args: argparse.Namespace) -> int:
    out = Path(args.out_dir)
    if out.exists() and any(out.iterdir()) and not args.force:
        print(f"error: {out.name} is not empty (use --force to overwrite)", file=sys.stderr)
        return 2
    inputs = write_demo(out, args.seed)
    outputs = write_outputs(out, out / "out")
    print(f"Wrote {len(inputs)} input files and {len(outputs)} reports of synthetic data "
          f"(no real patients). Try: denial-lab report {args.out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="denial-lab",
        description="Claim denial analysis from X12 835 remittance files and a claims CSV: "
                    "denial rates by payer, reason code, category, department and CPT, appeal "
                    "overturn, preventable denials, A/R aging, contract underpayment, a rework "
                    "worklist and data-quality flags. Synthetic data only.",
    )
    p.add_argument("--version", action="version", version=f"denial-lab {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def data_args(sp: argparse.ArgumentParser, top: bool = False) -> None:
        sp.add_argument("data_dir", help="folder with remits/*.835 and/or claims.csv (appeals.csv,"
                        " balances.csv, contracts.csv and policy.toml optional), a single 835 "
                        "file, or a claims CSV file")
        sp.add_argument("--policy", help="policy TOML (default: DATA_DIR/policy.toml)")
        sp.add_argument("--as-of", help="as-of date YYYY-MM-DD for aging and worklist age "
                        "(default: policy as_of, else today)")
        sp.add_argument("-o", "--out", help="write to this file instead of stdout")
        if top:
            sp.add_argument("--top", type=int, help="worklist length (default: policy top_n)")

    r = sub.add_parser("report", help="denials, appeals, A/R, underpayment, worklist and flags")
    data_args(r, top=True)
    r.add_argument("--format", choices=("text", "json", "csv", "html"), default="text")
    r.add_argument("--limit", type=int, default=12,
                   help="text format: list at most N flags (default 12, 0 = all)")
    r.set_defaults(func=cmd_report)

    f = sub.add_parser("flags", help="data-quality flags only")
    data_args(f)
    f.add_argument("--format", choices=("text", "csv", "json"), default="text")
    f.add_argument("--rule", help=f"only this rule ({', '.join(RULES)})")
    f.set_defaults(func=cmd_flags)

    w = sub.add_parser("worklist", help="open denials ranked by dollars x recoverability")
    data_args(w, top=True)
    w.add_argument("--format", choices=("csv", "json"), default="csv")
    w.set_defaults(func=cmd_worklist)

    c = sub.add_parser("claims", help="one CSV row per claim after merging 835 and CSV input")
    data_args(c)
    c.set_defaults(func=cmd_claims)

    d = sub.add_parser("demo", help="write the synthetic dataset and every report")
    d.add_argument("out_dir")
    d.add_argument("--seed", type=int, default=SEED)
    d.add_argument("--force", action="store_true", help="write into a non-empty folder")
    d.set_defaults(func=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
