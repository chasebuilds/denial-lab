"""Denial, appeal, payment-timing, A/R, contract and worklist measures."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta

from denial_lab.codes import BUCKETS
from denial_lab.model import DECIDED, Claim, Dataset, Flag, Plb, Policy
from denial_lab.quality import check
from denial_lab.stats import mean, median, percentile


@dataclass
class Group:
    """Denial counts and dollars for one key (a payer, a CARC, a month, ...)."""

    key: str
    claims: int = 0
    billed: int = 0
    denied_claims: int = 0
    denied_cents: int = 0
    recovered_cents: int = 0
    final_claims: int = 0
    appealed: int = 0
    decided: int = 0
    overturned: int = 0
    preventable_cents: int = 0

    @property
    def rate_count(self) -> float | None:
        return self.denied_claims / self.claims if self.claims else None

    @property
    def rate_dollars(self) -> float | None:
        return self.denied_cents / self.billed if self.billed else None

    @property
    def final_cents(self) -> int:
        return self.denied_cents - self.recovered_cents

    @property
    def overturn_rate(self) -> float | None:
        return self.overturned / self.decided if self.decided else None


@dataclass
class Dist:
    key: str
    n: int
    mean: float | None
    median: float | None
    p90: float | None


@dataclass
class Appeals:
    denied_claims: int
    appealed: int
    decided: int
    overturned: int
    upheld: int
    open_appeals: int
    denied_cents_decided: int
    recovered_cents: int
    recovered_cents_decided: int

    @property
    def appeal_rate(self) -> float | None:
        return self.appealed / self.denied_claims if self.denied_claims else None

    @property
    def overturn_rate(self) -> float | None:
        return self.overturned / self.decided if self.decided else None

    @property
    def recovery_rate(self) -> float | None:
        return self.recovered_cents_decided / self.denied_cents_decided \
            if self.denied_cents_decided else None


@dataclass
class Aging:
    as_of: date
    total: int
    labels: list[str]
    cents: list[int]
    counts: list[int]
    by_payer: dict[str, list[int]]
    days_in_ar: float | None
    mean_age: float | None
    over90_share: float | None
    unaged_cents: int
    unmatched_cents: int


@dataclass
class UnderRow:
    payer: str
    compared: int
    underpaid: int
    expected: int
    allowed: int
    shortfall: int


@dataclass
class UnderClaim:
    claim_id: str
    payer: str
    code: str
    expected: int
    allowed: int
    shortfall: int


@dataclass
class WorkItem:
    rank: int
    claim_id: str
    payer: str
    dept: str
    code: str
    carc: str
    category: str
    preventable: bool
    denied: int
    open_cents: int
    recoverability: float
    score: int
    age_days: int | None
    appeal_status: str


@dataclass
class Analysis:
    org: str
    as_of: date
    policy: Policy
    claims: list[Claim]
    flags: list[Flag]
    plbs: list[Plb]
    totals: dict[str, int]
    payers: list[Group]
    categories: list[Group]
    carcs: list[Group]
    depts: list[Group]
    codes: list[Group]
    months: list[Group]
    appeals: Appeals
    preventable: tuple[int, int]  # denied cents preventable, not preventable
    pay_days: Dist
    pay_days_payer: list[Dist]
    aging: Aging | None
    under: list[UnderRow]
    under_claims: list[UnderClaim]
    worklist: list[WorkItem]
    open_worklist_total: int
    rarcs: list[tuple[str, int]]
    notes: list[str] = field(default_factory=list)


def _tally(g: Group, c: Claim, denied: int, recovered: int, whole: bool) -> None:
    """Add one claim's contribution; `whole` groups also count the claim and its billed."""
    if whole:
        g.claims += 1
        g.billed += c.billed
    g.denied_claims += 1
    g.denied_cents += denied
    g.recovered_cents += recovered
    g.final_claims += 1 if denied - recovered > 0 else 0
    g.appealed += 1 if c.appealed else 0
    if c.appeal_outcome in DECIDED:
        g.decided += 1
        g.overturned += 1 if c.appeal_outcome in ("overturned", "partial") else 0


def by_claim(claims: list[Claim], key: Callable[[Claim], str], pol: Policy) -> list[Group]:
    groups: dict[str, Group] = {}
    for c in claims:
        g = groups.setdefault(key(c), Group(key(c)))
        if not c.denied:
            g.claims += 1
            g.billed += c.billed
            continue
        _tally(g, c, c.denied_cents, c.recovered_cents, True)
        g.preventable_cents += sum(a for k, a in c.denial_parts if pol.preventable_of(k))
    return sorted(groups.values(), key=lambda g: (-g.denied_cents, g.key))


def by_part(claims: list[Claim], key: Callable[[str], str], pol: Policy) -> list[Group]:
    """Group by reason code or category: a claim counts once per key and its dollars split."""
    groups: dict[str, Group] = {}
    n, billed = len(claims), sum(c.billed for c in claims)
    for c in claims:
        if not c.denied:
            continue
        sums: dict[str, int] = defaultdict(int)
        for carc, cents in c.denial_parts:
            sums[key(carc)] += cents
        for k, cents in sums.items():
            g = groups.setdefault(k, Group(k, claims=n, billed=billed))
            share = cents / c.denied_cents if c.denied_cents else 0
            rec = round(c.recovered_cents * share)
            _tally(g, c, cents, rec, False)
            g.preventable_cents += sum(a for k2, a in c.denial_parts
                                       if key(k2) == k and pol.preventable_of(k2))
    return sorted(groups.values(), key=lambda g: (-g.denied_cents, g.key))


def _dist(key: str, xs: list[int]) -> Dist:
    return Dist(key, len(xs), mean(xs), median(xs), percentile(xs, 90))


def _aging(ds: Dataset, claims: list[Claim], as_of: date, pol: Policy) -> Aging | None:
    if not ds.balances:
        return None
    by_id = {c.claim_id: c for c in claims}
    cents = [0] * len(BUCKETS)
    counts = [0] * len(BUCKETS)
    by_payer: dict[str, list[int]] = {}
    unaged = unmatched = 0
    age_weight = 0
    for cid, bal in ds.balances.items():
        c = by_id.get(cid)
        if c is None:
            unmatched += bal
            continue
        start = c.submit_date or c.service_date
        if start is None:
            unaged += bal
            continue
        age = max((as_of - start).days, 0)
        i = next(i for i, (_, lo, hi) in enumerate(BUCKETS) if lo <= age <= hi)
        cents[i] += bal
        counts[i] += 1
        by_payer.setdefault(c.payer_label, [0] * len(BUCKETS))[i] += bal
        age_weight += age * bal
    aged = sum(cents)
    lo_d = as_of - timedelta(days=pol.ar_lookback_days)
    recent = sum(c.billed for c in claims if c.submit_date and lo_d < c.submit_date <= as_of)
    daily = recent / pol.ar_lookback_days
    total = aged + unaged + unmatched
    return Aging(as_of, total, [b[0] for b in BUCKETS], cents, counts,
                 dict(sorted(by_payer.items())), total / daily if daily else None,
                 age_weight / aged if aged else None,
                 (cents[3] + cents[4]) / aged if aged else None, unaged, unmatched)


def _under(ds: Dataset, claims: list[Claim], pol: Policy) -> tuple[list[UnderRow],
                                                                    list[UnderClaim]]:
    rows: dict[str, UnderRow] = {}
    items: list[UnderClaim] = []
    for c in claims:
        exp = ds.contracts.get((c.payer.strip(), c.code))
        if exp is None or c.denied or c.allowed is None or c.paid <= 0 or len(c.services) > 1:
            continue
        r = rows.setdefault(c.payer_label, UnderRow(c.payer_label, 0, 0, 0, 0, 0))
        r.compared += 1
        r.expected += exp
        r.allowed += c.allowed
        if c.allowed < exp * (1 - pol.underpay_tol):
            r.underpaid += 1
            r.shortfall += exp - c.allowed
            items.append(UnderClaim(c.claim_id, c.payer_label, c.code, exp, c.allowed,
                                    exp - c.allowed))
    items.sort(key=lambda u: (-u.shortfall, u.claim_id))
    return sorted(rows.values(), key=lambda r: (-r.shortfall, r.payer)), items


def _rarcs(claims: list[Claim]) -> list[tuple[str, int]]:
    n: dict[str, int] = defaultdict(int)
    for c in claims:
        for r in {*c.rarcs, *(r for s in c.services for r in s.rarcs)}:
            n[r] += 1
    return sorted(n.items(), key=lambda kv: (-kv[1], kv[0]))


def analyze(ds: Dataset, as_of: date) -> Analysis:
    pol = ds.policy
    claims, flags, reversed_out = check(ds)
    denied = [c for c in claims if c.denied]
    appealed = [c for c in denied if c.appealed]
    decided = [c for c in denied if c.appeal_outcome in DECIDED]
    over = [c for c in decided if c.appeal_outcome in ("overturned", "partial")]
    appeals = Appeals(
        len(denied), len(appealed), len(decided), len(over),
        sum(1 for c in decided if c.appeal_outcome == "upheld"),
        sum(1 for c in appealed if c.appeal_outcome not in DECIDED
            and c.appeal_status not in ("closed", "written_off")),
        sum(c.denied_cents for c in decided), sum(c.recovered_cents for c in denied),
        sum(c.recovered_cents for c in decided))
    prev = sum(a for c in denied for k, a in c.denial_parts if pol.preventable_of(k))
    total_denied = sum(c.denied_cents for c in denied)
    days = [(c.paid_date - c.submit_date).days for c in claims
            if c.paid_date and c.submit_date and c.paid_date >= c.submit_date]
    by_pay: dict[str, list[int]] = defaultdict(list)
    for c in claims:
        if c.paid_date and c.submit_date and c.paid_date >= c.submit_date:
            by_pay[c.payer_label].append((c.paid_date - c.submit_date).days)
    work = []
    for c in (x for x in denied if x.is_open_denial):
        carc = c.primary_carc
        rec = pol.recoverability_of(carc)
        start = c.paid_date or c.submit_date
        work.append((round(c.net_denied * rec), c, carc, rec, start))
    work.sort(key=lambda t: (-t[0], t[1].claim_id))
    items = [WorkItem(i, c.claim_id, c.payer_label, c.dept, c.code, carc,
                      pol.category_of(carc), pol.preventable_of(carc), c.denied_cents,
                      c.net_denied, rec, score, None if start is None else (as_of - start).days,
                      c.appeal_status or "none")
             for i, (score, c, carc, rec, start) in enumerate(work[:pol.top_n], 1)]
    under, under_claims = _under(ds, claims, pol)
    totals = {
        "files": len(ds.files), "claims": len(claims), "claims_835": sum(
            1 for c in claims if c.source == "835"),
        "claims_csv": sum(1 for c in claims if c.source == "csv"),
        "billed_cents": sum(c.billed for c in claims),
        "paid_cents": sum(c.paid for c in claims),
        "denied_claims": len(denied), "denied_cents": total_denied,
        "final_denied_claims": sum(1 for c in denied if c.net_denied > 0),
        "final_denied_cents": sum(c.net_denied for c in denied),
        "open_denials": len(work), "open_cents": sum(c.net_denied for _, c, *_ in work),
        "plbs": len(ds.plbs), "plb_cents": sum(p.total for p in ds.plbs),
        "flags": len(flags), "dropped": len(ds.claims) - len(claims) - reversed_out,
        "reversals": reversed_out,
    }
    return Analysis(
        org=pol.org_name, as_of=as_of, policy=pol, claims=claims, flags=flags, plbs=ds.plbs,
        totals=totals, payers=by_claim(claims, lambda c: c.payer_label, pol),
        categories=by_part(claims, pol.category_of, pol),
        carcs=by_part(claims, lambda k: k or "(none)", pol),
        depts=by_claim(claims, lambda c: c.dept or "(none)", pol),
        codes=by_claim(claims, lambda c: c.code or "(none)", pol),
        months=sorted(by_claim(claims, lambda c: f"{c.service_date:%Y-%m}" if c.service_date
                               else "(no date)", pol), key=lambda g: g.key),
        appeals=appeals, preventable=(prev, total_denied - prev), pay_days=_dist("all", days),
        pay_days_payer=[_dist(k, v) for k, v in sorted(by_pay.items())],
        aging=_aging(ds, claims, as_of, pol), under=under, under_claims=under_claims,
        worklist=items, open_worklist_total=len(work), rarcs=_rarcs(claims))

