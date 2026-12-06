"""Load a dataset folder: 835 files, claims CSV, appeals, balances, contracts and policy."""

from __future__ import annotations

import csv
import re
import tomllib
from dataclasses import replace
from datetime import date
from pathlib import Path

from denial_lab.codes import CATEGORIES, GROUPS
from denial_lab.model import Adj, Claim, Dataset, Policy, Problem
from denial_lab.util import parse_date, parse_money
from denial_lab.x12 import parse_835

REMIT_SUFFIXES = (".835", ".edi", ".x12", ".era")
CARC_RE = re.compile(r"[A-Z]?\d{1,3}")
ALIASES = {
    "claim_id": ("claimid", "claim", "id", "claimnumber", "claimno"),
    "payer": ("payer", "payername", "insurer", "plan"),
    "billed": ("billed", "charges", "billedamount", "totalcharges", "charge"),
    "allowed": ("allowed", "allowedamount"),
    "paid": ("paid", "paidamount", "payment"),
    "patient_resp": ("patientresp", "patientresponsibility"),
    "service_date": ("servicedate", "dateofservice", "dos", "servicefrom"),
    "submit_date": ("submitdate", "submitteddate", "billdate", "datesubmitted"),
    "paid_date": ("paiddate", "denieddate", "remitdate", "adjudicationdate", "paiddenieddate"),
    "dept": ("dept", "department", "servicearea"),
    "cpt": ("cpt", "cptcode", "hcpcs"),
    "drg": ("drg", "drgcode"),
    "code": ("code", "cptdrg"),
    "carc": ("carc", "carccodes", "reasoncodes", "adjustments"),
    "appeal_status": ("appealstatus",),
    "appeal_outcome": ("appealoutcome",),
    "recovered": ("recovered", "appealrecovered", "recoveredamount"),
    "status": ("status", "claimstatus"),
}


class InputError(Exception):
    """Bad input the user can fix; the message names the file and line."""


def norm(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", h.lower())


def parse_date_strict(text: str, what: str) -> date:
    d = parse_date(text)
    if d is None:
        raise InputError(f"{what} must be a date like 2026-12-01, got {text!r}")
    return d


def _read_csv(path: Path, required: tuple[str, ...]) -> list[dict[str, str]]:
    """Rows keyed by canonical column name, plus `_line`."""
    try:
        fh = path.open(encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise InputError(f"cannot read {path.name}: {exc.strerror}") from exc
    with fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if not header:
            raise InputError(f"{path.name} is empty")
        lookup = {norm(h): i for i, h in enumerate(header)}
        cols: dict[str, int] = {}
        for canon, names in ALIASES.items():
            for n in (canon.replace("_", ""), *names):
                if n in lookup:
                    cols[canon] = lookup[n]
                    break
        for need in required:
            if need not in cols:
                raise InputError(f"{path.name} needs a {need} column")
        rows = []
        for fields in reader:
            if not any(f.strip() for f in fields):
                continue
            row = {c: fields[i].strip() if i < len(fields) else "" for c, i in cols.items()}
            row["_line"] = str(reader.line_num)
            rows.append(row)
    return rows


def parse_carc_field(text: str) -> tuple[list[Adj], list[str]]:
    """'CO-45:300.00;CO-97:150.00' or bare '97;50' into Adj items, plus unusable tokens."""
    adjs: list[Adj] = []
    bad: list[str] = []
    for tok in re.split(r"[;|,\s]+", text.strip()):
        if not tok:
            continue
        head, _, amt = tok.partition(":")
        group, _, carc = head.rpartition("-")
        carc = carc.upper()
        cents = parse_money(amt) if amt else None
        if (group and group.upper() not in GROUPS) or not CARC_RE.fullmatch(carc) \
                or (amt and cents is None):
            bad.append(tok)
            continue
        adjs.append(Adj(group.upper(), carc, cents, "", "claim"))
    return adjs, bad


def load_claims_csv(path: Path) -> tuple[list[Claim], list[Problem]]:
    rows = _read_csv(path, ("claim_id", "billed"))
    claims: list[Claim] = []
    problems: list[Problem] = []
    name = path.name
    for r in rows:
        line = int(r["_line"])
        cid = r["claim_id"]
        if not cid:
            raise InputError(f"{name} line {line}: claim_id is blank")

        def bad(msg: str, dropped: bool = False, cid: str = cid, line: int = line) -> None:
            problems.append(Problem(name, line, cid, msg, dropped))

        billed = parse_money(r["billed"])
        paid = parse_money(r.get("paid", "")) if r.get("paid") else 0
        if billed is None or paid is None:
            bad(f"billed ({r['billed']!r}) or paid ({r.get('paid', '')!r}) is not a number; "
                "claim dropped", True)
            continue
        c = Claim(claim_id=cid, source="csv", file=name, row=line, payer=r.get("payer", ""),
                  billed=billed, paid=paid, dept=r.get("dept", ""),
                  code=r.get("drg") or r.get("cpt") or r.get("code", ""),
                  status=r.get("status", "").lower().replace(" ", "_"),
                  appeal_status=r.get("appeal_status", "").lower().replace(" ", "_"),
                  appeal_outcome=r.get("appeal_outcome", "").lower().replace(" ", "_"))
        for col in ("allowed", "patient_resp", "recovered"):
            if r.get(col):
                v = parse_money(r[col])
                if v is None:
                    bad(f"{col} {r[col]!r} is not a number")
                elif col == "recovered":
                    c.recovered = v
                else:
                    setattr(c, col, v)
        for col in ("service_date", "submit_date", "paid_date"):
            if r.get(col):
                d = parse_date(r[col])
                if d is None:
                    bad(f"{col} {r[col]!r} is not a date")
                setattr(c, col, d)
        c.adjustments, toks = parse_carc_field(r.get("carc", ""))
        for t in toks:
            bad(f"reason code entry {t!r} is not like CO-45:100.00 or 45")
        claims.append(c)
    return claims, problems


def load_appeals(path: Path, claims: list[Claim]) -> None:
    """Fill appeal fields on claims (by claim_id) from appeals.csv; blank fields are kept."""
    rows = _read_csv(path, ("claim_id",))
    by_id = {c.claim_id: c for c in claims}
    for r in rows:
        c = by_id.get(r["claim_id"])
        if c is None:
            continue
        c.appeal_status = r.get("appeal_status", "").lower().replace(" ", "_") or c.appeal_status
        c.appeal_outcome = (r.get("appeal_outcome", "").lower().replace(" ", "_")
                            or c.appeal_outcome)
        if r.get("recovered"):
            c.recovered = parse_money(r["recovered"]) or c.recovered


def load_balances(path: Path) -> dict[str, int]:
    """claim_id -> open balance in cents (repeated ids add up)."""
    out: dict[str, int] = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = {norm(h): h for h in reader.fieldnames or []}
        idc = cols.get("claimid") or cols.get("claim")
        balc = cols.get("balance") or cols.get("openbalance") or cols.get("arbalance")
        if not idc or not balc:
            raise InputError(f"{path.name} needs claim_id and balance columns")
        for row in reader:
            cents = parse_money(row[balc] or "")
            if not (row[idc] or "").strip():
                continue
            if cents is None:
                raise InputError(f"{path.name} line {reader.line_num}: balance "
                                 f"{row[balc]!r} is not a number")
            out[row[idc].strip()] = out.get(row[idc].strip(), 0) + cents
    return out


def load_contracts(path: Path) -> dict[tuple[str, str], int]:
    """(payer, code) -> expected allowed amount in cents."""
    out: dict[tuple[str, str], int] = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = {norm(h): h for h in reader.fieldnames or []}
        pc, cc = cols.get("payer"), cols.get("code") or cols.get("cpt") or cols.get("cptdrg")
        ac = cols.get("expectedallowed") or cols.get("allowed") or cols.get("rate")
        if not (pc and cc and ac):
            raise InputError(f"{path.name} needs payer, code and expected_allowed columns")
        for row in reader:
            cents = parse_money(row[ac] or "")
            if cents is None:
                raise InputError(f"{path.name} line {reader.line_num}: expected_allowed "
                                 f"{row[ac]!r} is not a number")
            out[(row[pc].strip(), row[cc].strip())] = cents
    return out


POLICY_KEYS = {
    "": {"org_name", "as_of", "flags", "analysis", "categories", "preventable",
         "carc_preventable", "recoverability", "carc"},
    "flags": {"balance_tolerance"},
    "analysis": {"top_n", "ar_lookback_days", "underpay_tolerance"},
}


def load_policy(path: Path | None) -> Policy:
    if path is None:
        return Policy()
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise InputError(f"cannot read policy {path.name}: {exc}") from exc
    for section, keys in POLICY_KEYS.items():
        block = raw if section == "" else raw.get(section, {})
        extra = set(block) - keys
        if extra:
            raise InputError(f"policy {path.name}: unknown key {sorted(extra)[0]!r}"
                             + (f" in [{section}]" if section else ""))
    pol = Policy()
    if "org_name" in raw:
        pol = replace(pol, org_name=str(raw["org_name"]))
    if "as_of" in raw:
        v = raw["as_of"]
        pol = replace(pol, as_of=v if isinstance(v, date) else parse_date_strict(str(v), "as_of"))
    fl, an = raw.get("flags", {}), raw.get("analysis", {})
    if "balance_tolerance" in fl:
        pol = replace(pol, balance_tol=round(float(fl["balance_tolerance"]) * 100))
    if "top_n" in an:
        n = int(an["top_n"])
        if n < 1:
            raise InputError("policy top_n must be at least 1")
        pol = replace(pol, top_n=n)
    if "ar_lookback_days" in an:
        n = int(an["ar_lookback_days"])
        if n < 1:
            raise InputError("policy ar_lookback_days must be at least 1")
        pol = replace(pol, ar_lookback_days=n)
    if "underpay_tolerance" in an:
        t = float(an["underpay_tolerance"])
        if not 0 <= t < 1:
            raise InputError("policy underpay_tolerance must be from 0 up to 1")
        pol = replace(pol, underpay_tol=t)
    cats = {str(k): str(v) for k, v in raw.get("categories", {}).items()}
    for k, v in cats.items():
        if v not in CATEGORIES:
            raise InputError(f"policy [categories] {k!r}: {v!r} is not one of "
                             f"{', '.join(CATEGORIES)}")
    pol = replace(pol, categories=cats)
    prev = dict(pol.preventable)
    for k, v in raw.get("preventable", {}).items():
        if k not in CATEGORIES or not isinstance(v, bool):
            raise InputError(f"policy [preventable] {k!r} must be a category set to true/false")
        prev[k] = v
    rec = dict(pol.recoverability)
    for k, v in raw.get("recoverability", {}).items():
        if k not in CATEGORIES or not isinstance(v, int | float) or not 0 <= v <= 1:
            raise InputError(f"policy [recoverability] {k!r} must be a category set from 0 to 1")
        rec[k] = float(v)
    cp = {}
    for k, v in raw.get("carc_preventable", {}).items():
        if not isinstance(v, bool):
            raise InputError(f"policy [carc_preventable] {k!r} must be true or false")
        cp[str(k)] = v
    return replace(pol, preventable=prev, recoverability=rec, carc_preventable=cp,
                   extra_carc={str(k): str(v) for k, v in raw.get("carc", {}).items()})


def remit_files(root: Path) -> list[Path]:
    found = [p for d in (root, root / "remits") if d.is_dir() for p in d.iterdir()
             if p.is_file() and p.suffix.lower() in REMIT_SUFFIXES]
    return sorted(found, key=lambda p: (p.name.lower(), str(p)))


def load_dataset(data: str | Path, policy_path: str | Path | None = None) -> Dataset:
    root = Path(data)
    if not root.exists():
        raise InputError(f"{root.name or root} does not exist")
    single = root.is_file()
    base = root.parent if single else root
    pol_file = Path(policy_path) if policy_path else (base / "policy.toml")
    pol = load_policy(pol_file if pol_file.exists() else None)
    if policy_path and not pol_file.exists():
        raise InputError(f"policy file {pol_file.name} does not exist")
    ds = Dataset(claims=[], policy=pol)
    if single and root.suffix.lower() == ".csv":
        c, pr = load_claims_csv(root)
        ds.claims += c
        ds.problems += pr
        ds.files.append(root.name)
    else:
        for f in [root] if single else remit_files(root):
            r = parse_835(f.read_bytes().decode("utf-8", errors="replace"), f.name)
            ds.claims += r.claims
            ds.plbs += r.plbs
            ds.problems += r.problems
            ds.files.append(f.name)
        csv_path = base / "claims.csv"
        if not single and csv_path.exists():
            c, pr = load_claims_csv(csv_path)
            ds.claims += c
            ds.problems += pr
            ds.files.append(csv_path.name)
    if not ds.files:
        raise InputError(f"{root.name or root}: no remit files (.835) or claims.csv found")
    if not single:
        if (base / "appeals.csv").exists():
            load_appeals(base / "appeals.csv", ds.claims)
        if (base / "balances.csv").exists():
            ds.balances = load_balances(base / "balances.csv")
        if (base / "contracts.csv").exists():
            ds.contracts = load_contracts(base / "contracts.csv")
    return ds
