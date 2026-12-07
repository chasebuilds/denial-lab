"""Reader for X12 835 remittance advice (ERA), modeled on the public 835 structure.

Separators come from the ISA segment: the element separator is the character after "ISA", the
component separator is ISA16 (position 104) and the segment terminator follows it (position
105). Handled segments: ISA, GS, ST, BPR, TRN, N1, CLP, CAS, NM1, SVC, DTM, REF, LQ, MOA, MIA,
PLB, SE. Others are skipped. A bad segment never raises: it becomes a Problem and the claim is
dropped only when an amount it needs cannot be read.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from denial_lab.codes import GROUPS
from denial_lab.model import Adj, Claim, Plb, Problem, Service
from denial_lab.util import parse_date, parse_money

ISA_LEN = 106
STATUS = {"4": "denied", "22": "reversal"}


@dataclass
class Remit:
    file: str
    claims: list[Claim] = field(default_factory=list)
    plbs: list[Plb] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    payer: str = ""
    payee: str = ""
    trace: str = ""
    pay_date: date | None = None
    segments: int = 0
    separators: tuple[str, str, str] = ("*", ":", "~")


def read_isa(text: str) -> tuple[str, str, str] | None:
    """(element, component, terminator) from a well-formed ISA header, else None."""
    if len(text) < ISA_LEN or not text.startswith("ISA"):
        return None
    elem, sub, term = text[3], text[104], text[105]
    if text[:ISA_LEN - 1].count(elem) != 16 or elem == term or elem.isalnum() or term.isalnum():
        return None
    return elem, sub, term


def split_segments(text: str) -> tuple[tuple[str, str, str], list[str]] | None:
    text = text.lstrip("﻿ \t\r\n")
    seps = read_isa(text)
    if seps is None:
        return None
    raw = text.split(seps[2])
    return seps, [s.strip("\r\n \t") for s in raw if s.strip("\r\n \t")]


def _cas(parts: list[str], level: str) -> tuple[list[Adj], list[str]]:
    """Adjustments from CAS elements; messages for anything unusable."""
    out: list[Adj] = []
    msgs: list[str] = []
    group = parts[1] if len(parts) > 1 else ""
    if group not in GROUPS:
        return out, [f"CAS group code {group!r} is not one of {'/'.join(GROUPS)}"]
    # Quantity is optional and trailing empty elements are omitted, so pad the last triple.
    body = parts[2:] + [""] * (-len(parts[2:]) % 3)
    if len(body) > 18:
        msgs.append(f"CAS has {len(body) // 3} adjustment triples; the 835 allows six")
    for i in range(0, len(body), 3):
        carc, amt, qty = body[i], body[i + 1], body[i + 2]
        if not (carc or amt or qty):
            continue
        if carc and not amt:
            msgs.append(f"CAS has a partial adjustment triple (reason code {carc!r} with no "
                        "amount)")
            continue
        cents = parse_money(amt)
        if not carc or cents is None:
            msgs.append(f"CAS adjustment {carc!r} amount {amt!r} is not usable")
            continue
        out.append(Adj(group, carc, cents, qty, level))
    return out, msgs


def parse_835(text: str, file: str) -> Remit:
    r = Remit(file)
    split = split_segments(text)
    if split is None:
        r.problems.append(Problem(file, 1, "", "ISA header is missing or malformed (it must be "
                                  f"{ISA_LEN - 1} characters, 16 elements, then a terminator)",
                                  True))
        return r
    (elem, sub, term), segs = split
    r.separators = (elem, sub, term)
    r.segments = len(segs)
    cur: Claim | None = None
    svc: Service | None = None
    bad = False  # current claim cannot be used
    st_at = 0
    seen_st = False
    n1 = ""

    def problem(row: int, msg: str, dropped: bool = False) -> None:
        r.problems.append(Problem(file, row, cur.claim_id if cur else "", msg, dropped))

    def close() -> None:
        nonlocal cur, svc, bad
        if cur is not None and not bad:
            if svc is not None:
                cur.services.append(svc)
            if not cur.code and cur.services:
                cur.code = cur.services[0].code
            if cur.service_date is None and cur.services:
                cur.service_date = next((s.service_date for s in cur.services
                                         if s.service_date), None)
            r.claims.append(cur)
        cur = svc = None
        bad = False

    for idx, seg in enumerate(segs, 1):
        e = seg.split(elem)
        sid = e[0]

        def g(i: int, e: list[str] = e) -> str:
            return e[i].strip() if i < len(e) else ""

        if sid == "ST":
            seen_st, st_at = True, idx
            if g(1) != "835":
                problem(idx, f"transaction set {g(1)!r} is not an 835; file skipped", True)
                return r
        elif sid == "SE":
            close()
            if not g(1).isdigit() or int(g(1)) != idx - st_at + 1:
                problem(idx, f"SE01 count {g(1)!r} does not match the {idx - st_at + 1} "
                        "segments from ST to SE")
        elif sid == "BPR":
            d = parse_date(g(16))
            if g(16) and d is None:
                problem(idx, f"BPR16 date {g(16)!r} is not CCYYMMDD")
            r.pay_date = d or r.pay_date
        elif sid == "TRN":
            r.trace = g(2)
        elif sid == "N1" and cur is None:
            n1 = g(1)
            if n1 == "PR":
                r.payer = g(2)
            elif n1 == "PE":
                r.payee = g(2)
        elif sid == "CLP":
            close()
            billed, paid = parse_money(g(3)), parse_money(g(4))
            if not g(1) or billed is None or paid is None or len(e) < 5:
                r.problems.append(Problem(file, idx, g(1), "CLP is missing the claim id or has "
                                          f"an unusable billed ({g(3)!r}) or paid ({g(4)!r}) "
                                          "amount; claim dropped", True))
                bad = True
                cur = Claim(g(1), "835", file, idx)
                continue
            pr = parse_money(g(5)) if g(5) else None
            status = STATUS.get(g(2), "processed")
            cur = Claim(claim_id=g(1), source="835", file=file, row=idx, payer=r.payer,
                        billed=billed, paid=paid, patient_resp=pr, status=status,
                        paid_date=r.pay_date, code=g(11),
                        allowed=None if status in ("denied", "reversal") else paid + (pr or 0))
        elif cur is None:
            if sid == "DTM" and g(1) == "405":
                r.pay_date = parse_date(g(2)) or r.pay_date
            elif sid == "PLB":
                _plb(r, e, idx, file, sub)
            continue
        elif sid == "PLB":
            close()
            _plb(r, e, idx, file, sub)
        elif bad:
            continue
        elif sid == "CAS":
            adjs, msgs = _cas(e, "service" if svc else "claim")
            (svc.adjustments if svc else cur.adjustments).extend(adjs)
            for m in msgs:
                problem(idx, m)
        elif sid == "SVC":
            if svc is not None:
                cur.services.append(svc)
            comp = g(1).split(sub)
            billed, paid = parse_money(g(2)), parse_money(g(3))
            if billed is None or paid is None:
                problem(idx, f"SVC billed ({g(2)!r}) or paid ({g(3)!r}) amount is not usable; "
                        "claim dropped", True)
                bad = True
                svc = None
                continue
            svc = Service(code=comp[1] if len(comp) > 1 else comp[0], billed=billed, paid=paid)
        elif sid == "DTM":
            d = parse_date(g(2))
            if g(2) and d is None:
                problem(idx, f"DTM{g(1)} date {g(2)!r} is not CCYYMMDD")
            elif g(1) == "232":
                cur.service_date = d
            elif g(1) == "050":
                cur.submit_date = d
            elif g(1) == "472" and svc is not None:
                svc.service_date = d
        elif sid == "REF" and g(1) == "LU":
            cur.dept = g(2)
        elif sid == "LQ" and g(1) == "HE" and g(2):
            (svc.rarcs if svc else cur.rarcs).append(g(2))
        elif sid == "MOA":
            cur.rarcs.extend(x for x in (g(i) for i in range(3, 8)) if x)
        elif sid == "MIA":
            cur.rarcs.extend(x for x in (g(5), *(g(i) for i in range(20, 25))) if x)
        # NM1 (patient QC, rendering 82), GS, GE, IEA and other segments are read but unused
    close()
    if not seen_st:
        r.problems.append(Problem(file, 0, "", "no ST segment found", True))
    return r


def _plb(r: Remit, e: list[str], idx: int, file: str, sub: str) -> None:
    pairs = e[3:]
    entries: list[tuple[str, int]] = []
    if len(pairs) % 2:
        r.problems.append(Problem(file, idx, "", "PLB has a reason code with no amount"))
    for i in range(0, len(pairs) - len(pairs) % 2, 2):
        cents = parse_money(pairs[i + 1])
        reason = pairs[i].split(sub)[0]
        if cents is None or not reason:
            r.problems.append(Problem(file, idx, "", f"PLB entry {pairs[i]!r} amount "
                                      f"{pairs[i + 1]!r} is not usable"))
            continue
        entries.append((reason, cents))
    r.plbs.append(Plb(file, idx, e[1] if len(e) > 1 else "", parse_date(e[2]) if len(e) > 2
                      else None, tuple(entries)))
