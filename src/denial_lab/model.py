"""Data classes shared by the parser, loader, quality checks and analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from functools import cached_property

from denial_lab.codes import (
    CARC,
    DEFAULT_PREVENTABLE,
    DEFAULT_RECOVERABILITY,
    NON_DENIAL,
)

MISSING_PAYER = "(missing)"
DECIDED = ("overturned", "partial", "upheld")
CLOSED = ("closed", "written_off", "writeoff", "written-off")


@dataclass(frozen=True)
class Adj:
    """One CAS triple: group code, reason code (CARC), amount in cents (None if unknown)."""

    group: str
    carc: str
    amount: int | None
    qty: str = ""
    level: str = "claim"

    @property
    def denial(self) -> bool:
        # PR is the patient's share; CR (correction and reversal, a pre-5010 group) undoes an
        # earlier adjustment rather than denying anything.
        return self.group not in ("PR", "CR") and self.carc not in NON_DENIAL


@dataclass
class Service:
    code: str
    billed: int
    paid: int
    adjustments: list[Adj] = field(default_factory=list)
    rarcs: list[str] = field(default_factory=list)
    service_date: date | None = None


@dataclass
class Claim:
    claim_id: str
    source: str  # "835" or "csv"
    file: str
    row: int  # segment number (835) or line number (csv)
    payer: str = ""
    billed: int = 0
    paid: int = 0
    allowed: int | None = None
    patient_resp: int | None = None
    status: str = ""  # "denied", "reversal", "processed", or a CSV status word
    code: str = ""
    dept: str = ""
    service_date: date | None = None
    submit_date: date | None = None
    paid_date: date | None = None
    adjustments: list[Adj] = field(default_factory=list)
    rarcs: list[str] = field(default_factory=list)
    services: list[Service] = field(default_factory=list)
    appeal_status: str = ""
    appeal_outcome: str = ""
    recovered: int = 0

    @property
    def payer_label(self) -> str:
        return self.payer.strip() or MISSING_PAYER

    @property
    def where(self) -> str:
        return f"{self.file}:{self.row}"

    @cached_property
    def all_adjustments(self) -> list[Adj]:
        return [*self.adjustments, *(a for s in self.services for a in s.adjustments)]

    @cached_property
    def denial_parts(self) -> list[tuple[str, int]]:
        """(CARC, cents) for each denial adjustment.

        A bare code with no amount on a claim that was not paid takes the billed amount not
        explained elsewhere; on a part-paid claim its amount is unknown and counted as 0.
        """
        adjs = [a for a in self.all_adjustments if a.denial]
        parts = [(a.carc, a.amount) for a in adjs if a.amount is not None and a.amount > 0]
        bare = [a.carc for a in adjs if a.amount is None]
        if bare:
            if self.paid <= 0 and not self.allowed:
                rest = max(self.billed - sum(a.amount for a in self.all_adjustments
                                             if a.amount is not None), 0)
                share, extra = divmod(rest, len(bare))
                parts += [(c, share + (extra if i == len(bare) - 1 else 0))
                          for i, c in enumerate(bare)]
            else:
                parts += [(c, 0) for c in bare]
        if not parts and self.status == "denied":
            parts = [("", max(self.billed - self.paid, 0))]
        return parts

    @cached_property
    def denied_cents(self) -> int:
        return sum(c for _, c in self.denial_parts)

    @cached_property
    def denied(self) -> bool:
        return self.status == "denied" or bool(self.denial_parts)

    @property
    def recovered_cents(self) -> int:
        return min(max(self.recovered, 0), self.denied_cents)

    @property
    def net_denied(self) -> int:
        return self.denied_cents - self.recovered_cents

    @property
    def primary_carc(self) -> str:
        return max(self.denial_parts, key=lambda p: (p[1], p[0]), default=("", 0))[0]

    @property
    def appealed(self) -> bool:
        return self.appeal_status not in ("", "none")

    @property
    def is_open_denial(self) -> bool:
        return (self.denied and self.net_denied > 0 and self.appeal_status not in CLOSED
                and self.appeal_outcome != "upheld")


@dataclass(frozen=True)
class Plb:
    file: str
    row: int
    provider: str
    fiscal_date: date | None
    entries: tuple[tuple[str, int], ...]  # (reason code, cents) as written in the file

    @property
    def total(self) -> int:
        return sum(a for _, a in self.entries)


@dataclass(frozen=True)
class Problem:
    """A malformed segment or row. `dropped` is True when the claim could not be used."""

    file: str
    row: int
    claim_id: str
    message: str
    dropped: bool = False


@dataclass
class Policy:
    org_name: str = "Synthetic Community Hospital (fictional)"
    as_of: date | None = None
    balance_tol: int = 1  # cents
    top_n: int = 25
    ar_lookback_days: int = 90
    underpay_tol: float = 0.02
    categories: dict[str, str] = field(default_factory=dict)  # CARC -> category overrides
    preventable: dict[str, bool] = field(default_factory=lambda: dict(DEFAULT_PREVENTABLE))
    carc_preventable: dict[str, bool] = field(default_factory=dict)
    recoverability: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_RECOVERABILITY))
    extra_carc: dict[str, str] = field(default_factory=dict)

    def category_of(self, carc: str) -> str:
        if carc in self.categories:
            return self.categories[carc]
        return CARC.get(carc, ("", "other"))[1]

    def preventable_of(self, carc: str) -> bool:
        if carc in self.carc_preventable:
            return self.carc_preventable[carc]
        return self.preventable.get(self.category_of(carc), False)

    def recoverability_of(self, carc: str) -> float:
        return self.recoverability.get(self.category_of(carc), 0.0)

    def known(self, carc: str) -> bool:
        return carc in CARC or carc in self.extra_carc


@dataclass
class Dataset:
    claims: list[Claim]
    plbs: list[Plb] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)
    policy: Policy = field(default_factory=Policy)
    balances: dict[str, int] = field(default_factory=dict)
    contracts: dict[tuple[str, str], int] = field(default_factory=dict)
    files: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Flag:
    id: str
    rule: str
    severity: str
    file: str
    row: int
    claim_id: str
    message: str

