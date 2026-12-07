"""Data-quality flags DL001 to DL010. A flag says "review this", not "this is wrong"."""

from __future__ import annotations

from collections import defaultdict

from denial_lab.model import Claim, Dataset, Flag
from denial_lab.util import fmt_money

# rule -> (title, severity, claim left out of the analysis?)
RULES: dict[str, tuple[str, str, str]] = {
    "DL001": ("CLP totals differ from the sum of its SVC lines", "error", "no"),
    "DL002": ("Adjustments do not balance (billed - adjustments != paid)", "error", "no"),
    "DL003": ("Reason code (CARC) not in the known table", "warning", "no"),
    "DL004": ("Duplicate claim id", "warning", "yes"),
    "DL005": ("Denied claim with a payment", "error", "no"),
    "DL006": ("Negative paid amount", "warning", "no"),
    "DL007": ("Dates out of order", "warning", "no"),
    "DL008": ("PLB provider-level adjustment present", "warning", "no"),
    "DL009": ("Malformed segment or row", "error", "if unusable"),
    "DL010": ("Payer missing", "warning", "no"),
}
IGNORED_RULES = frozenset({"DL004"})


def _money(c: int) -> str:
    return fmt_money(c)


def check(ds: Dataset) -> tuple[list[Claim], list[Flag], int]:
    """Claims kept for analysis, every flag (ids assigned) and how many reversal records
    (CLP02 = 22) and claims they reverse were left out of the rates.

    A reversal cancels an earlier adjudication of the same claim id, so it is not a new claim:
    it and the earlier copy leave the rates, and a later copy of that id (the correction) is
    kept without a DL004 flag. Reversals are still checked for flags.
    """
    tol = ds.policy.balance_tol
    raw: list[tuple[str, str, int, str, str]] = []  # rule, file, row, claim id, message

    def add(rule: str, c: Claim, msg: str) -> None:
        raw.append((rule, c.file, c.row, c.claim_id, msg))

    checked: list[Claim] = []
    first: dict[str, Claim] = {}
    reversed_out: set[int] = set()  # id() of reversals and the claims they cancel
    for c in ds.claims:
        if c.status == "reversal":
            orig = first.pop(c.claim_id, None)
            reversed_out.update({id(c)} | ({id(orig)} if orig is not None else set()))
            checked.append(c)
            continue
        if c.claim_id in first:
            add("DL004", c, f"claim id also read at {first[c.claim_id].where}; this copy is "
                "left out")
            continue
        first[c.claim_id] = c
        checked.append(c)
    for c in checked:
        if c.services:
            sb, sp = sum(s.billed for s in c.services), sum(s.paid for s in c.services)
            if abs(sb - c.billed) > tol or abs(sp - c.paid) > tol:
                add("DL001", c, f"CLP billed {_money(c.billed)} paid {_money(c.paid)} vs SVC "
                    f"lines billed {_money(sb)} paid {_money(sp)}")
        adjs = c.all_adjustments
        if (c.source == "835" or adjs) and all(a.amount is not None for a in adjs):
            total = sum(a.amount or 0 for a in adjs)
            if abs(c.billed - total - c.paid) > tol:
                add("DL002", c, f"billed {_money(c.billed)} - adjustments {_money(total)} = "
                    f"{_money(c.billed - total)}, but paid is {_money(c.paid)}")
        seen: list[str] = []
        for a in adjs:
            if a.carc not in seen and not ds.policy.known(a.carc):
                seen.append(a.carc)
                add("DL003", c, f"reason code {a.group + '-' if a.group else ''}{a.carc} is not "
                    "in the known table (add it under [carc] in the policy if it is valid)")
        if c.status == "denied" and c.paid > 0:
            add("DL005", c, f"claim is denied but {_money(c.paid)} was paid")
        if c.paid < 0 or any(s.paid < 0 for s in c.services):
            low = min([c.paid, *(s.paid for s in c.services)])
            add("DL006", c, f"paid amount is negative ({_money(low)})")
        for a_name, a, b_name, b in (("service date", c.service_date, "submit date", c.submit_date),
                                     ("submit date", c.submit_date, "paid date", c.paid_date),
                                     ("service date", c.service_date, "paid date", c.paid_date)):
            if a and b and a > b:
                add("DL007", c, f"{a_name} {a} is after {b_name} {b}")
                break
        if not c.payer.strip():
            add("DL010", c, "no payer name (N1*PR or payer column)")
    for p in ds.problems:
        raw.append(("DL009", p.file, p.row, p.claim_id, p.message))
    for pl in ds.plbs:
        what = ", ".join(f"{r} {_money(a)}" for r, a in pl.entries) or "no usable entry"
        raw.append(("DL008", pl.file, pl.row, "", f"provider-level adjustment ({what}) for "
                    f"provider {pl.provider or '?'}; not tied to a claim, review"))
    counts: dict[str, int] = defaultdict(int)
    flags: list[Flag] = []
    for rule, file, row, cid, msg in sorted(raw, key=lambda t: t[0]):
        counts[rule] += 1
        flags.append(Flag(f"{rule}-{counts[rule]:03d}", rule, RULES[rule][1], file, row, cid,
                          msg))
    return [c for c in checked if id(c) not in reversed_out], flags, len(reversed_out)
