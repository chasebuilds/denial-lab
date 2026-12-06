"""Small hand-built 835 text and claims for tests. Everything is synthetic."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from denial_lab.analysis import analyze
from denial_lab.model import Adj, Claim, Dataset, Policy
from denial_lab.x12 import parse_835

AS_OF = date(2026, 12, 1)


def isa(elem: str = "*", sub: str = ":", term: str = "~") -> str:
    parts = ["ISA", "00", " " * 10, "00", " " * 10, "ZZ", "SENDER".ljust(15), "ZZ",
             "RECEIVER".ljust(15), "260601", "1200", "^", "00501", "000000001", "0", "P", sub]
    out = elem.join(parts) + term
    assert len(out) == 106
    return out


def era(body: list[list[str]], *, elem: str = "*", sub: str = ":", term: str = "~",
        payer: str | None = "Payer A", pay_date: str = "20260601", newline: bool = True,
        se_count: int | None = None, st: str = "835") -> str:
    """A whole transaction: ISA, GS, ST, BPR, N1, body segments, SE, GE, IEA."""
    head: list[list[str]] = [["ST", st, "0001"], ["BPR", "I", "100.00", "C", "ACH", "CCP", "01",
                                                  "000000000", "DA", "0000000", "1000000000", "",
                                                  "01", "000000000", "DA", "0000000", pay_date],
                             ["TRN", "1", "TRACE1", "1000000000"]]
    if payer is not None:
        head.append(["N1", "PR", payer])
    head.append(["N1", "PE", "SYNTHETIC HOSPITAL"])
    n = len(head) + len(body) + 1
    tail = [["SE", str(n if se_count is None else se_count), "0001"], ["GE", "1", "1"],
            ["IEA", "1", "000000001"]]
    sep = "\n" if newline else ""
    segs = [["GS", "HP", "SENDER", "RECEIVER", "20260601", "1200", "1", "X", "005010X221A1"],
            *head, *body, *tail]
    return isa(elem, sub, term) + sep + sep.join(elem.join(s) + term for s in segs) + sep


def clp(cid: str = "C1", status: str = "1", billed: str = "100.00", paid: str = "60.00",
        pr: str = "10.00", drg: str = "") -> list[str]:
    seg = ["CLP", cid, status, billed, paid, pr, "CI", "ICN1", "11", "1", "", drg]
    while seg[-1] == "":
        seg.pop()
    return seg


def simple_claim(cid: str = "C1", sub: str = ":") -> list[list[str]]:
    """Billed 100.00, CO-45 30.00, PR-2 10.00, paid 60.00: balanced, one service line."""
    return [clp(cid), ["REF", "LU", "Radiology"], ["DTM", "232", "20260501"],
            ["DTM", "050", "20260503"], ["SVC", f"HC{sub}71046", "100.00", "60.00", "", "1"],
            ["DTM", "472", "20260501"], ["CAS", "CO", "45", "30.00", "1"],
            ["CAS", "PR", "2", "10.00", "1"]]


def parse(text: str, name: str = "t.835"):
    return parse_835(text, name)


def claim(cid: str = "C1", *, billed: int = 10000, paid: int = 6000, allowed: int | None = None,
          payer: str = "Payer A", source: str = "csv", adjs: list[Adj] | None = None,
          **kw) -> Claim:
    c = Claim(claim_id=cid, source=source, file="x.csv", row=2, payer=payer, billed=billed,
              paid=paid, allowed=allowed, **kw)
    c.adjustments = list(adjs or [])
    return c


def adj(group: str, carc: str, cents: int | None) -> Adj:
    return Adj(group, carc, cents)


def run(claims: list[Claim], pol: Policy | None = None, **ds_kw):
    ds = Dataset(claims, policy=pol or Policy(), **ds_kw)
    return analyze(ds, AS_OF)


def policy(**kw) -> Policy:
    return replace(Policy(), **kw)


def rules(an) -> list[str]:
    return [f.rule for f in an.flags]


def denied_claim(cid: str, payer: str = "Payer A", carc: str = "50", cents: int = 10000,
                 **kw) -> Claim:
    """A fully denied CSV claim: billed == denied amount, nothing paid."""
    return claim(cid, billed=cents, paid=0, allowed=0, payer=payer,
                 adjs=[adj("CO", carc, cents)], **kw)


def paid_claim(cid: str, payer: str = "Payer A", billed: int = 10000, **kw) -> Claim:
    """Billed 100.00: CO-45 40.00, paid 60.00."""
    return claim(cid, billed=billed, paid=billed * 6 // 10, allowed=billed * 6 // 10,
                 payer=payer, adjs=[adj("CO", "45", billed * 4 // 10)], **kw)
