"""Seeded synthetic data: 835 remittance files, a claims CSV and side tables, with planted defects.

Everything is invented. Payers are "Payer A" to "Payer F", identifiers are placeholders, no real
patient, NPI, payer id, routing or account number appears. Each flag rule has a known number of
planted defects (PLANTED); the rest of the data is clean, so the flags a run reports equal the
plan. Deterministic for a given seed (random.Random with an explicit seed).
"""

from __future__ import annotations

import csv
import io
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from denial_lab.util import plain_money

SEED = 20261205
AS_OF = date(2026, 12, 1)
START = date(2026, 4, 1)
END = date(2026, 10, 31)
N_CLAIMS = 1100
PLANTED = {"DL001": 5, "DL002": 6, "DL003": 5, "DL004": 4, "DL005": 5, "DL006": 4,
           "DL007": 6, "DL008": 4, "DL009": 6, "DL010": 4}
CLAIM_COLUMNS = ["claim_id", "payer", "billed", "allowed", "paid", "service_date", "submit_date",
                 "paid_date", "dept", "cpt", "drg", "carc", "status", "appeal_status",
                 "appeal_outcome", "recovered"]

POLICY_TOML = """org_name = "Synthetic Community Hospital (fictional)"
as_of = 2026-12-01             # A/R snapshot date and the age base for the worklist

[flags]
balance_tolerance = 0.01       # DL001 / DL002: dollars of difference allowed

[analysis]
top_n = 25                     # worklist length
ar_lookback_days = 90          # days in A/R = balance / (billed in this window / days)
underpay_tolerance = 0.02      # flag allowed amounts more than 2% under the contract rate

[categories]                   # CARC -> category overrides
"242" = "eligibility"

[preventable]                  # category -> preventable?
medical_necessity = false

[carc_preventable]             # CARC overrides
"119" = false

[recoverability]               # category -> chance a worked denial is recovered (0 to 1)
coding = 0.80
"""


@dataclass
class Payer:
    name: str
    pid: str
    kind: str  # "835" or "csv" or "csv-bare"
    deny: float
    delay: int
    factor: float
    weight: float
    cycle: int = 0
    elem: str = "*"
    sub: str = ":"
    term: str = "~"
    newline: bool = True
    cat_w: dict[str, float] = field(default_factory=dict)


PAYERS = [
    Payer("Payer A", "PAYERA0001", "835", 0.10, 21, 0.55, 0.22, 14, "*", ":", "~", True,
          {"coding": 3, "eligibility": 1.5}),
    Payer("Payer B", "PAYERB0002", "835", 0.14, 28, 0.50, 0.16, 28, "|", ">", "~", False,
          {"authorization": 3.5, "medical_necessity": 2}),
    Payer("Payer C", "PAYERC0003", "835", 0.09, 18, 0.60, 0.17, 21, "+", ":", "'", True,
          {"cob": 2.5, "eligibility": 2}),
    Payer("Payer D", "PAYERD0004", "csv", 0.17, 35, 0.48, 0.15, 0, cat_w={
        "medical_necessity": 4, "authorization": 2}),
    Payer("Payer E", "PAYERE0005", "csv", 0.11, 24, 0.52, 0.17, 0, cat_w={"coding": 2}),
    Payer("Payer F", "PAYERF0006", "csv-bare", 0.13, 30, 0.45, 0.13, 0, cat_w={
        "timely_filing": 3, "duplicate": 2}),
]
# (code, drg?, dept, charge in cents, weight)
SERVICES = [
    ("99285", False, "ED", 245000, 9), ("99284", False, "ED", 165000, 9),
    ("71046", False, "Radiology", 41000, 8), ("74177", False, "Radiology", 198000, 5),
    ("70553", False, "Radiology", 310000, 4), ("80053", False, "Lab", 19000, 9),
    ("85025", False, "Lab", 12000, 8), ("93000", False, "Cardiology", 26000, 7),
    ("93306", False, "Cardiology", 145000, 5), ("93458", False, "Cardiology", 780000, 2),
    ("45378", False, "Surgery", 390000, 3), ("96413", False, "Oncology", 295000, 4),
    ("470", True, "Inpatient", 6200000, 1), ("291", True, "Inpatient", 3800000, 1),
    ("871", True, "Inpatient", 4450000, 1), ("194", True, "Inpatient", 3100000, 1),
]
EXTRA_LINES = {"ED": ["80053", "71046"], "Radiology": ["71046", "74177"],
               "Lab": ["80053", "85025"], "Cardiology": ["93000", "93306"],
               "Surgery": ["85025", "80053"], "Oncology": ["85025", "80053"]}
CHARGE = {s[0]: s[3] for s in SERVICES}
DEPT_OF = {s[0]: s[2] for s in SERVICES}
CAT_CARCS = {
    "eligibility": ["27", "31", "204", "26", "109"], "authorization": ["197", "15", "198", "242"],
    "coding": ["16", "97", "4", "11", "252"], "medical_necessity": ["50", "151", "167", "55"],
    "timely_filing": ["29"], "duplicate": ["18"], "cob": ["22"],
    "other": ["96", "119", "222", "129"],
}
CAT_BASE = {"eligibility": 3, "authorization": 4, "coding": 5, "medical_necessity": 4,
            "timely_filing": 1, "duplicate": 1, "cob": 2, "other": 2}
DEPT_CAT = {"Radiology": {"authorization": 2, "medical_necessity": 1.5},
            "Surgery": {"authorization": 2}, "ED": {"eligibility": 2},
            "Inpatient": {"medical_necessity": 2.5, "coding": 1.5}}
RARC_OF = {"97": "M15", "197": "N54", "15": "N54", "27": "N30", "31": "N30", "204": "N30",
           "18": "N522", "22": "N4", "252": "MA130", "222": "N362"}
APPEAL_P = {"coding": .75, "eligibility": .5, "authorization": .6, "medical_necessity": .7,
            "timely_filing": .15, "duplicate": .1, "cob": .6, "other": .35}
REC_P = {"coding": .8, "eligibility": .45, "authorization": .4, "medical_necessity": .5,
         "timely_filing": .1, "duplicate": .05, "cob": .7, "other": .3}
# Planted payment pattern (not a flag): these payers pay below contract on these codes.
UNDERPAY = {("Payer B", "71046"): .88, ("Payer B", "93306"): .88, ("Payer E", "291"): .91,
            ("Payer E", "93000"): .90}


@dataclass
class Line:
    code: str
    charge: int
    allowed: int
    denied: int = 0
    carc: str = ""
    pr: int = 0
    pr_carc: str = ""

    @property
    def contractual(self) -> int:
        return self.charge - self.denied - self.allowed


@dataclass
class Spec:
    n: int
    payer: Payer
    dept: str
    drg: bool
    lines: list[Line]
    service: date
    submit: date
    paid: date | None
    kind: str  # pending, paid, partial, denied
    cat: str = ""
    appeal: tuple[str, str, int] = ("", "", 0)
    tweaks: dict[str, str] = field(default_factory=dict)

    @property
    def cid(self) -> str:
        return f"C{self.n:06d}"

    @property
    def billed(self) -> int:
        return sum(x.charge for x in self.lines)

    @property
    def allowed(self) -> int:
        return sum(x.allowed for x in self.lines)

    @property
    def pr(self) -> int:
        return sum(x.pr for x in self.lines)

    @property
    def denied(self) -> int:
        return sum(x.denied for x in self.lines)

    @property
    def net(self) -> int:
        return self.allowed - self.pr

    @property
    def code(self) -> str:
        return self.lines[0].code


def contract(p: Payer, code: str) -> int:
    return round(CHARGE[code] * p.factor / 100) * 100


def contracts_csv() -> str:
    rows = [{"payer": p.name, "code": s[0], "expected_allowed": plain_money(contract(p, s[0]))}
            for p in PAYERS for s in SERVICES]
    return _csv(["payer", "code", "expected_allowed"], rows)


def _csv(cols: list[str], rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def _choose(rng: random.Random, weights: list[float]) -> int:
    return rng.choices(range(len(weights)), weights)[0]


def simulate(rng: random.Random) -> list[Spec]:
    specs: list[Spec] = []
    codes = [s for s in SERVICES]
    for n in range(1, N_CLAIMS + 1):
        p = PAYERS[_choose(rng, [q.weight for q in PAYERS])]
        code, drg, dept, _, _ = codes[_choose(rng, [s[4] for s in codes])]
        service = START + timedelta(days=rng.randrange((END - START).days + 1))
        submit = service + timedelta(days=rng.randint(3, 9) if drg else rng.randint(1, 6))
        lines = [code]
        if not drg and p.kind == "835" and rng.random() < 0.3:
            lines += rng.sample(EXTRA_LINES.get(dept, []), k=min(rng.randint(1, 2),
                                                                    len(EXTRA_LINES.get(dept, []))))
        delay = max(7, round(rng.gauss(p.delay, 6)))
        paid = submit + timedelta(days=delay)
        if p.cycle:
            k = -((submit + timedelta(days=delay) - START).days // -p.cycle)
            paid = START + timedelta(days=k * p.cycle)
        if paid > AS_OF:
            kind, paid_d = "pending", None
        else:
            kind, paid_d = "paid", paid
        s = Spec(n, p, dept, drg, [], service, submit, paid_d, kind)
        deny = p.deny * (1.4 if drg else 1.0)
        full = partial = False
        if kind == "paid" and rng.random() < deny:
            cw = [CAT_BASE[c] * p.cat_w.get(c, 1) * DEPT_CAT.get(dept, {}).get(c, 1)
                  for c in CAT_BASE]
            s.cat = list(CAT_BASE)[_choose(rng, cw)]
            carc = rng.choice(CAT_CARCS[s.cat])
            partial = p.kind != "csv-bare" and rng.random() < 0.25
            full = not partial
            s.kind = "partial" if partial else "denied"
        else:
            carc = ""
        ls = [Line(c, CHARGE[c], round(contract(p, c) * UNDERPAY.get((p.name, c), 1.0)
                                       if rng.random() < 0.75 else contract(p, c)))
              for c in lines]
        pick = rng.randrange(len(ls))
        for i, ln in enumerate(ls):
            if full:
                ln.allowed, ln.denied, ln.carc = 0, ln.charge, carc
            elif partial and i == pick:
                f = 1.0 if len(ls) > 1 else rng.uniform(0.2, 0.5)
                ln.denied = round(ln.charge * f / 100) * 100
                ln.allowed = round(ln.allowed * (1 - f) / 100) * 100 if f < 1 else 0
                ln.carc = carc
            if ln.allowed:
                roll = rng.random()
                if roll < 0.25:
                    ln.pr, ln.pr_carc = min(rng.choice([2500, 3500, 5000]), ln.allowed // 2), "3"
                elif roll < 0.45:
                    ln.pr, ln.pr_carc = min(rng.choice([10000, 25000, 50000]), ln.allowed // 2), "1"
                elif roll < 0.65:
                    ln.pr, ln.pr_carc = round(ln.allowed * rng.choice([.1, .2]) / 100) * 100, "2"
        s.lines = ls
        if s.kind in ("denied", "partial"):
            _appeal(rng, s, carc)
        specs.append(s)
    return specs


def _appeal(rng: random.Random, s: Spec, carc: str) -> None:
    age = (AS_OF - s.paid).days if s.paid else 0
    if age < 25 or rng.random() > APPEAL_P[s.cat]:
        s.appeal = ("written_off" if age > 120 and rng.random() < 0.5 else "none", "", 0)
        return
    if rng.random() < 0.2 or age < 60:
        s.appeal = ("pending", "", 0)
        return
    r = rng.random()
    if r < REC_P[s.cat] * 0.85:
        s.appeal = ("closed", "overturned", s.denied)
    elif r < REC_P[s.cat]:
        s.appeal = ("closed", "partial", round(s.denied * rng.uniform(0.3, 0.7) / 100) * 100)
    else:
        s.appeal = ("closed", "upheld", 0)


def _take(rng: random.Random, pool: list[Spec], n: int, used: set[int]) -> list[Spec]:
    cand = [s for s in pool if s.n not in used]
    if len(cand) < n:
        raise AssertionError(f"not enough claims to plant {n} defects ({len(cand)} left)")
    out = rng.sample(cand, n)
    used.update(s.n for s in out)
    return sorted(out, key=lambda s: s.n)


def plant(rng: random.Random, specs: list[Spec]) -> dict[str, list[Spec]]:
    """Mark specs with tweaks; returns the claims chosen per rule."""
    used: set[int] = set()
    adj = [s for s in specs if s.kind != "pending"]
    r835 = [s for s in adj if s.payer.kind == "835"]
    rcsv = [s for s in adj if s.payer.kind == "csv"]
    clean835 = [s for s in r835 if s.kind == "paid"]
    out: dict[str, list[Spec]] = {}
    out["DL001"] = _take(rng, [s for s in clean835 if not s.drg], 5, used)
    for s in out["DL001"]:
        s.tweaks["svc_billed_off"] = "10000"
    d2a = _take(rng, [s for s in clean835 if any(x.contractual for x in s.lines)], 3, used)
    d2b = _take(rng, [s for s in rcsv if s.kind == "paid"], 3, used)
    out["DL002"] = d2a + d2b
    for s in out["DL002"]:
        s.tweaks["cas_off"] = "2500"
    d3a = _take(rng, [s for s in clean835 if s.pr], 3, used)
    d3b = _take(rng, [s for s in rcsv if s.kind == "paid" and s.pr], 2, used)
    out["DL003"] = d3a + d3b
    for s, code in zip(out["DL003"], ["888", "999", "777", "888", "999"], strict=True):
        s.tweaks["unknown_carc"] = code
    d5a = _take(rng, [s for s in r835 if s.kind == "partial"], 3, used)
    d5b = _take(rng, [s for s in rcsv if s.kind == "partial"], 2, used)
    out["DL005"] = d5a + d5b
    for s in out["DL005"]:
        s.tweaks["denied_status"] = "1"
    d6a = _take(rng, [s for s in clean835 if s.drg], 2, used)
    d6b = _take(rng, [s for s in rcsv if s.kind == "paid"], 2, used)
    out["DL006"] = d6a + d6b
    for s in out["DL006"]:
        s.tweaks["reversal"] = "1"
    d7a = _take(rng, [s for s in r835 if s.kind == "paid"], 3, used)
    d7b = _take(rng, [s for s in rcsv if s.kind == "paid"], 3, used)
    out["DL007"] = d7a + d7b
    for s, how in zip(out["DL007"], ["submit_after_paid", "submit_after_paid",
                                     "service_after_submit", "paid_before_submit",
                                     "paid_before_submit", "service_after_submit"],
                      strict=True):
        s.tweaks[how] = "1"
    csv_any = [s for s in adj if s.payer.kind != "835" and s.kind == "paid"]
    out["DL010"] = _take(rng, csv_any, 4, used)
    for s in out["DL010"]:
        s.tweaks["no_payer"] = "1"
    d9a = _take(rng, [s for s in r835 if s.kind == "paid" and s.drg is False], 3, used)
    d9b = _take(rng, [s for s in rcsv if s.kind == "paid"], 2, used)
    out["DL009"] = d9a + d9b
    for s, how in zip(out["DL009"], ["bad_billed", "cas_stray", "bad_dtm", "bad_billed",
                                     "bad_date"], strict=True):
        s.tweaks[how] = "1"
    # the sixth DL009 defect is a wrong SE count in one file (see write_demo)
    out["DL004"] = _take(rng, [s for s in clean835 if s.n not in used], 2, used) + \
        _take(rng, [s for s in rcsv if s.kind == "paid"], 1, used) + \
        _take(rng, [s for s in clean835], 1, used)
    for s, how in zip(out["DL004"], ["dup_in_file", "dup_in_file", "dup_csv", "dup_cross"],
                      strict=True):
        s.tweaks[how] = "1"
    return out


def money(c: int) -> str:
    return plain_money(c)


def _d8(d: date | None) -> str:
    return "" if d is None else f"{d:%Y%m%d}"


def line_cas(ln: Line, s: Spec) -> list[list[str]]:
    """CAS segments for one line (or the whole claim when it has no SVC lines)."""
    co: list[str] = []
    contractual = ln.contractual
    if "cas_off" in s.tweaks and contractual and ln is next(
            x for x in s.lines if x.contractual):
        contractual += int(s.tweaks["cas_off"])
    if "reversal" in s.tweaks and contractual and ln is next(
            x for x in s.lines if x.contractual):
        contractual += 2 * s.net
    if contractual:
        co += ["45", money(contractual), "1"]
    if ln.denied:
        co += [ln.carc, money(ln.denied), "1"]
    segs = [["CAS", "CO", *co]] if co else []
    if ln.pr:
        code = s.tweaks.get("unknown_carc", ln.pr_carc)
        segs.append(["CAS", "PR", code, money(ln.pr), "1"])
    return segs


def claim_segments(s: Spec, ctrl: int) -> list[list[str]]:
    paid = s.net
    status = "1"
    if s.kind == "denied" and "denied_status" not in s.tweaks:
        status = "4" if s.n % 7 else "1"
    if "denied_status" in s.tweaks:
        status = "4"
    if "reversal" in s.tweaks:
        paid, status = -s.net, "22"
    billed = money(s.billed)
    if "bad_billed" in s.tweaks:
        billed = "12x.00"
    clp = ["CLP", s.cid, status, billed, money(paid), money(s.pr) if s.pr else "", "CI",
           f"ICN{ctrl:09d}", "11", "1", "", s.lines[0].code if s.drg else ""]
    while clp[-1] == "":
        clp.pop()
    submit = s.submit
    service = s.service
    if "submit_after_paid" in s.tweaks and s.paid:
        submit = s.paid + timedelta(days=5)
    if "service_after_submit" in s.tweaks:
        service = s.submit + timedelta(days=4)
    segs = [clp, ["NM1", "QC", "1", "SYNTH", "PATIENT", "", "", "", "MI", f"P{s.n:05d}"],
            ["NM1", "82", "2", "SYNTHETIC PROVIDER", "", "", "", "", "XX", "0000000001"],
            ["REF", "LU", s.dept], ["DTM", "232", _d8(service)],
            ["DTM", "050", "20261345" if "bad_dtm" in s.tweaks else _d8(submit)]]
    if s.drg:
        segs += line_cas(s.lines[0], s)
        if s.lines[0].carc in RARC_OF:
            segs.append(["LQ", "HE", RARC_OF[s.lines[0].carc]])
    else:
        for i, ln in enumerate(s.lines):
            billed_svc = ln.charge + (int(s.tweaks["svc_billed_off"])
                                      if i == 0 and "svc_billed_off" in s.tweaks else 0)
            segs += [["SVC", f"HC{s.payer.sub}{ln.code}", money(billed_svc),
                      money(ln.allowed - ln.pr), "", "1"], ["DTM", "472", _d8(service)],
                     *line_cas(ln, s)]
            if ln.carc in RARC_OF:
                segs.append(["LQ", "HE", RARC_OF[ln.carc]])
    if "cas_stray" in s.tweaks:
        first = next(g for g in segs if g[0] == "CAS")
        first.append("97")
    return segs


def isa(p: Payer, d: date, ctrl: int) -> str:
    parts = ["ISA", "00", " " * 10, "00", " " * 10, "ZZ", p.pid.ljust(15), "ZZ",
             "HOSPITAL0001".ljust(15), f"{d:%y%m%d}", "1200", "^", "00501", f"{ctrl:09d}", "0",
             "P", p.sub]
    out = p.elem.join(parts) + p.term
    assert len(out) == 106 and out[3] == p.elem
    return out


def render_835(p: Payer, d: date, specs: list[Spec], ctrl: int, plb: list[str] | None,
               bad_se: bool = False) -> str:
    total = sum(-s.net if "reversal" in s.tweaks else s.net for s in specs)
    body: list[list[str]] = []
    for s in specs:
        body += claim_segments(s, ctrl * 1000 + s.n % 1000)
        if "dup_in_file" in s.tweaks:
            body += claim_segments(s, ctrl * 1000 + s.n % 1000)
    plb_total = 0
    if plb:
        body.append(["PLB", "0000000001", f"{d.year}1231", f"{plb[0]}{p.sub}REF{ctrl}", plb[1]])
        plb_total = round(float(plb[1]) * 100)
    head = [["GS", "HP", p.pid, "HOSPITAL0001", _d8(d), "1200", str(ctrl), "X", "005010X221A1"],
            ["ST", "835", f"{ctrl:04d}"],
            ["BPR", "I", money(total - plb_total), "C", "ACH", "CCP", "01", "000000000", "DA",
             "0000000", "1000000000", "", "01", "000000000", "DA", "0000000", _d8(d)],
            ["TRN", "1", f"TRACE{ctrl:06d}", "1000000000"], ["N1", "PR", p.name],
            ["N1", "PE", "SYNTHETIC COMMUNITY HOSPITAL", "XX", "0000000001"]]
    n_se = len(head) - 1 + len(body) + 1  # ST..SE inclusive (head minus GS, plus SE)
    tail = [["SE", str(n_se + (1 if bad_se else 0)), f"{ctrl:04d}"], ["GE", "1", str(ctrl)],
            ["IEA", "1", f"{ctrl:09d}"]]
    segs = [*head, *body, *tail]
    sep = "\n" if p.newline else ""
    return isa(p, d, ctrl) + sep + sep.join(p.elem.join(g) + p.term for g in segs) + sep


def csv_row(s: Spec, bare: bool) -> dict[str, str]:
    cas = []
    for ln in s.lines:
        contractual = ln.contractual
        if "cas_off" in s.tweaks and contractual:
            contractual += int(s.tweaks["cas_off"])
        paid = s.net
        if "reversal" in s.tweaks and contractual:
            contractual += 2 * s.net
            paid = -s.net
        if contractual:
            cas.append(("CO", "45", contractual))
        if ln.denied:
            cas.append(("CO", ln.carc, ln.denied))
        if ln.pr:
            cas.append(("PR", s.tweaks.get("unknown_carc", ln.pr_carc), ln.pr))
    paid = -s.net if "reversal" in s.tweaks else s.net
    if s.kind == "pending":
        cas = []
    carc = ";".join(c for _, c, _ in cas) if bare else ";".join(
        f"{g}-{c}:{money(a)}" for g, c, a in cas)
    status = {"paid": "paid", "partial": "partial", "denied": "denied",
              "pending": "pending"}[s.kind]
    if "denied_status" in s.tweaks:
        status = "denied"
    submit, paid_d, service = s.submit, s.paid, s.service
    if "submit_after_paid" in s.tweaks and s.paid:
        submit = s.paid + timedelta(days=5)
    if "paid_before_submit" in s.tweaks:
        paid_d = s.submit - timedelta(days=3)
    if "service_after_submit" in s.tweaks:
        service = s.submit + timedelta(days=4)
    billed = "n/a" if "bad_billed" in s.tweaks else money(s.billed)
    row = {"claim_id": s.cid, "payer": "" if "no_payer" in s.tweaks else s.payer.name,
           "billed": billed, "allowed": "" if s.kind == "pending" else money(s.allowed),
           "paid": "" if s.kind == "pending" else money(paid),
           "service_date": service.isoformat(), "submit_date": submit.isoformat(),
           "paid_date": "" if paid_d is None else paid_d.isoformat(), "dept": s.dept,
           "cpt": "" if s.drg else s.code, "drg": s.code if s.drg else "",
           "carc": carc, "status": status, "appeal_status": s.appeal[0],
           "appeal_outcome": s.appeal[1], "recovered": money(s.appeal[2]) if s.appeal[2] else ""}
    if "bad_date" in s.tweaks:
        row["paid_date"] = "13/45/2026"
    return row


def balance(s: Spec) -> int:
    if s.kind == "pending":
        return s.billed
    open_denied = s.denied - s.appeal[2]
    if s.kind in ("denied", "partial") and s.appeal[0] in ("none", "pending", ""):
        return max(open_denied, 0)
    if s.kind == "paid" and s.pr and s.n % 3 == 0:
        return s.pr
    return 0


def generate(seed: int = SEED) -> dict[str, str]:
    """Return every input file (relative path -> text). Deterministic for a given seed."""
    rng = random.Random(seed)
    specs = simulate(rng)
    planted = plant(rng, specs)
    files: dict[str, str] = {}
    groups: dict[tuple[str, date], list[Spec]] = {}
    for s in specs:
        if s.payer.kind == "835" and s.kind != "pending":
            assert s.paid is not None
            groups.setdefault((s.payer.name, s.paid), []).append(s)
    plb_plan = {k: v for k, v in zip(
        sorted(groups)[3::9][:4], [("WO", "125.00"), ("L6", "18.40"), ("FB", "-60.00"),
                                   ("WO", "240.00")], strict=True)}
    bad_se_key = sorted(groups)[5]
    for i, ((name, d), grp) in enumerate(sorted(groups.items()), 1):
        p = next(q for q in PAYERS if q.name == name)
        text = render_835(p, d, sorted(grp, key=lambda s: s.n), i, plb_plan.get((name, d)),
                          (name, d) == bad_se_key)
        files[f"remits/remit_{name[-1].lower()}_{d.isoformat()}.835"] = text
    bad_billed_835 = {s.n for s in planted["DL009"] if "bad_billed" in s.tweaks
                      and s.payer.kind == "835"}
    assert bad_billed_835 and len(plb_plan) == 4
    rows = []
    for s in specs:
        if s.payer.kind == "835" and s.kind != "pending":
            continue
        rows.append(csv_row(s, s.payer.kind == "csv-bare"))
        if "dup_csv" in s.tweaks:
            rows.append(csv_row(s, False))
    for s in planted["DL004"]:
        if "dup_cross" in s.tweaks:
            rows.append(csv_row(s, False))
    files["claims.csv"] = _csv(CLAIM_COLUMNS, rows)
    appeals = [{"claim_id": s.cid, "appeal_status": s.appeal[0], "appeal_outcome": s.appeal[1],
                "recovered": money(s.appeal[2]) if s.appeal[2] else ""}
               for s in specs if s.payer.kind == "835" and s.appeal[0]]
    files["appeals.csv"] = _csv(["claim_id", "appeal_status", "appeal_outcome", "recovered"],
                                appeals)
    files["balances.csv"] = _csv(["claim_id", "balance"], [
        {"claim_id": s.cid, "balance": money(balance(s))} for s in specs if balance(s) > 0])
    files["contracts.csv"] = contracts_csv()
    files["policy.toml"] = POLICY_TOML
    return files


def write_demo(out_dir: str | Path, seed: int = SEED) -> list[Path]:
    out = Path(out_dir)
    paths = []
    for rel, text in generate(seed).items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))
        paths.append(p)
    return paths

