"""Text, JSON and CSV output."""

from __future__ import annotations

import csv
import io
import json

from denial_lab import __version__
from denial_lab.analysis import Analysis, Dist, Group, WorkItem
from denial_lab.codes import CARC, RARC
from denial_lab.model import Claim, Flag
from denial_lab.quality import RULES
from denial_lab.util import fmt_money, iso, num, pct, plain_money

NOTE = ("Synthetic data only. Flags are for review. Code tables are illustrative and partial; "
        "the official CARC and RARC lists are maintained by X12 and WPC. Recoverability weights "
        "are planning assumptions, not measured values.")


def usd(c: int | None) -> str:
    return "-" if c is None else "$" + fmt_money(c)


def _r(x: float | None, nd: int = 4) -> float | None:
    return None if x is None else round(x, nd)


def _d(c: int | None) -> float | None:
    return None if c is None else round(c / 100, 2)


def table(headers: list[str], rows: list[list[str]], left: int = 1) -> list[str]:
    """Plain-text table; the first `left` columns are left-aligned."""
    widths = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h)
              for i, h in enumerate(headers)]

    def fmt(cells: list[str]) -> str:
        return "  " + "  ".join(c.ljust(w) if i < left else c.rjust(w)
                                for i, (c, w) in enumerate(zip(cells, widths, strict=True)))

    return [fmt(headers)] + [fmt(r) for r in rows]


GROUP_HEADERS = ["Claims", "Denied", "Rate", "Denied $", "$ rate", "Final $", "Recovered $"]


def group_row(g: Group) -> list[str]:
    return [f"{g.claims:,}", f"{g.denied_claims:,}", pct(g.rate_count), usd(g.denied_cents),
            pct(g.rate_dollars), usd(g.final_cents), usd(g.recovered_cents)]


def group_dict(g: Group) -> dict[str, object]:
    return {"key": g.key, "claims": g.claims, "billed_dollars": _d(g.billed),
            "denied_claims": g.denied_claims, "denial_rate_count": _r(g.rate_count),
            "denied_dollars": _d(g.denied_cents), "denial_rate_dollars": _r(g.rate_dollars),
            "final_denied_claims": g.final_claims, "final_denied_dollars": _d(g.final_cents),
            "recovered_dollars": _d(g.recovered_cents),
            "preventable_dollars": _d(g.preventable_cents), "appealed": g.appealed,
            "decided": g.decided, "overturned": g.overturned,
            "overturn_rate": _r(g.overturn_rate)}


def dist_row(d: Dist) -> list[str]:
    return [d.key, f"{d.n:,}", num(d.mean), num(d.median), num(d.p90)]


def describe(carc: str) -> str:
    return CARC.get(carc, ("", ""))[0] or ("(no reason code)" if carc == "(none)" else "")


def _rate_lines(an: Analysis) -> list[str]:
    t, a = an.totals, an.appeals
    n = t["claims"]
    prev_all = an.preventable[0] + an.preventable[1]
    prev_share = an.preventable[0] / prev_all if prev_all else None
    return [
        f"  Files read / claims used          {t['files']:,} / {n:,} "
        f"({t['claims_835']:,} from 835, {t['claims_csv']:,} from CSV; {t['dropped']:,} dropped "
        "as duplicates or unreadable"
        + (f"; {t['reversals']:,} left out as reversals (CLP02 = 22) or the claims they reverse)"
           if t["reversals"] else ")"),
        f"  Billed / paid                     {usd(t['billed_cents'])} / {usd(t['paid_cents'])}",
        f"  Initial denials                   {t['denied_claims']:,} claims "
        f"({pct(t['denied_claims'] / n if n else None)}), {usd(t['denied_cents'])} "
        f"({pct(t['denied_cents'] / t['billed_cents'] if t['billed_cents'] else None)} of billed)",
        f"  Final denials (after appeals)     {t['final_denied_claims']:,} claims "
        f"({pct(t['final_denied_claims'] / n if n else None)}), {usd(t['final_denied_cents'])}",
        f"  Appeals                           {a.appealed:,} filed "
        f"({pct(a.appeal_rate)} of denials), {a.decided:,} decided, overturn rate "
        f"{pct(a.overturn_rate)}, {usd(a.recovered_cents)} recovered "
        f"({pct(a.recovery_rate)} of decided denial $)",
        f"  Preventable denial $              {usd(an.preventable[0])} of "
        f"{usd(an.preventable[0] + an.preventable[1])} "
        f"({pct(prev_share)})",
        f"  Days to payment                   median {num(an.pay_days.median)}, mean "
        f"{num(an.pay_days.mean)}, p90 {num(an.pay_days.p90)} (n={an.pay_days.n:,})",
        f"  Open denials to rework            {t['open_denials']:,} claims, "
        f"{usd(t['open_cents'])}",
        f"  PLB adjustments                   {t['plbs']:,} ({usd(t['plb_cents'])} as written; "
        "provider-level, review)",
        f"  Flags                             {t['flags']:,} "
        f"({sum(1 for f in an.flags if f.severity == 'error'):,} error, "
        f"{sum(1 for f in an.flags if f.severity == 'warning'):,} warning)",
    ]


def flags_text(flags: list[Flag], limit: int | None = None) -> str:
    if not flags:
        return "No flags.\n"
    shown = flags if not limit else flags[:limit]
    lines = [f"  {f.id}  {f.severity:<7} {f.file}:{f.row}  {f.claim_id or '-':<8} {f.message}"
             for f in shown]
    if len(shown) < len(flags):
        lines.append(f"  ... {len(flags) - len(shown)} more (use the flags command)")
    return "\n".join(lines) + "\n"


def to_text(an: Analysis, limit: int | None = 12) -> str:
    out = [f"denial-lab report: {an.org}",
           f"As of {an.as_of}. Dollars are charges and payments in USD. {NOTE}", "",
           "Summary", *_rate_lines(an), ""]

    def section(title: str, groups: list[Group], top: int | None = None, name: str = "") -> None:
        rows = [[g.key, *group_row(g)] for g in (groups[:top] if top else groups)]
        out.extend([title, *table([name or "Key", *GROUP_HEADERS], rows), ""])

    section("Denials by payer", an.payers, name="Payer")
    section("Denials by CARC category", an.categories, name="Category")
    crow = [[g.key, describe(g.key), *group_row(g)[1:]] for g in an.carcs[:12]]
    out.extend(["Denials by CARC (top 12; rates use all claims)",
                *table(["CARC", "Meaning (illustrative)", *GROUP_HEADERS[1:]], crow, 2), ""])
    section("Denials by department", an.depts, name="Dept")
    section("Denials by CPT or DRG (top 10)", an.codes, 10, "Code")
    a = an.appeals
    out += ["Appeals and recovery",
            f"  Denied claims {a.denied_claims:,}; appealed {a.appealed:,}; decided {a.decided:,} "
            f"({a.overturned:,} overturned or partial, {a.upheld:,} upheld); still open "
            f"{a.open_appeals:,}.",
            f"  Overturn rate {pct(a.overturn_rate)}; {usd(a.recovered_cents_decided)} "
            f"recovered of {usd(a.denied_cents_decided)} denied on decided appeals.", ""]
    prow = [[g.key, usd(g.denied_cents), usd(g.preventable_cents),
             pct(g.preventable_cents / g.denied_cents if g.denied_cents else None)]
            for g in an.categories]
    out += ["Preventable vs not (default mapping, configurable)",
            *table(["Category", "Denied $", "Preventable $", "Share"], prow), ""]
    out += ["Days to payment (submit to paid)",
            *table(["Payer", "n", "Mean", "Median", "P90"],
                   [dist_row(d) for d in [an.pay_days, *an.pay_days_payer]]), ""]
    if an.aging:
        ag = an.aging
        rows = [[lab, f"{n:,}", usd(c), pct(c / sum(ag.cents) if sum(ag.cents) else None)]
                for lab, n, c in zip(ag.labels, ag.counts, ag.cents, strict=True)]
        out += [f"A/R aging at {ag.as_of} (age from submit date)",
                *table(["Days", "Claims", "Balance", "Share"], rows),
                f"  Total balance {usd(ag.total)}; days in A/R {num(ag.days_in_ar)} "
                f"({an.policy.ar_lookback_days}-day billing window); mean age "
                f"{num(ag.mean_age)} days; over 90 days {pct(ag.over90_share)}.", ""]
    if an.under:
        rows = [[u.payer, f"{u.compared:,}", f"{u.underpaid:,}", usd(u.expected),
                 usd(u.allowed), usd(u.shortfall)] for u in an.under]
        out += ["Underpayment vs contract (single-code claims, denials excluded)",
                *table(["Payer", "Compared", "Under", "Expected $", "Allowed $", "Shortfall"],
                       rows), ""]
    wl = an.worklist[:10]
    rows = [[str(w.rank), w.claim_id, w.payer, w.dept, w.code, w.carc, w.category,
             usd(w.open_cents), f"{w.recoverability:.2f}", usd(w.score)] for w in wl]
    out += [f"Rework worklist (top {len(wl)} of {an.open_worklist_total:,} open denials; "
            "score = open $ x recoverability)",
            *table(["#", "Claim", "Payer", "Dept", "Code", "CARC", "Category", "Open $", "Rec.",
                    "Score"], rows, 7), ""]
    if an.rarcs:
        out += ["Remark codes seen (RARC, illustrative meanings)",
                *(f"  {k:<6} {v:>4}  {RARC.get(k, '(not in the illustrative table)')}"
                  for k, v in an.rarcs[:8]), ""]
    out += [f"Flags ({len(an.flags)})", flags_text(an.flags, limit or None).rstrip("\n")]
    return "\n".join(out).rstrip("\n") + "\n"


def flag_dict(f: Flag) -> dict[str, object]:
    return {"id": f.id, "rule": f.rule, "title": RULES[f.rule][0], "severity": f.severity,
            "file": f.file, "row": f.row, "claim_id": f.claim_id, "message": f.message}


def to_json(an: Analysis) -> str:
    a, ag = an.appeals, an.aging
    t = an.totals
    doc = {
        "tool": f"denial-lab {__version__}", "org": an.org, "as_of": iso(an.as_of),
        "synthetic_data_note": NOTE,
        "totals": {k: (_d(v) if k.endswith("_cents") else v) for k, v in t.items()},
        "payers": [group_dict(g) for g in an.payers],
        "categories": [group_dict(g) for g in an.categories],
        "carcs": [group_dict(g) | {"meaning": describe(g.key)} for g in an.carcs],
        "departments": [group_dict(g) for g in an.depts],
        "codes": [group_dict(g) for g in an.codes],
        "months": [group_dict(g) for g in an.months],
        "appeals": {"denied_claims": a.denied_claims, "appealed": a.appealed,
                    "decided": a.decided, "overturned": a.overturned, "upheld": a.upheld,
                    "open": a.open_appeals, "appeal_rate": _r(a.appeal_rate),
                    "overturn_rate": _r(a.overturn_rate),
                    "recovered_dollars": _d(a.recovered_cents),
                    "recovery_rate": _r(a.recovery_rate)},
        "preventable": {"preventable_dollars": _d(an.preventable[0]),
                        "not_preventable_dollars": _d(an.preventable[1])},
        "days_to_payment": [{"key": d.key, "n": d.n, "mean": _r(d.mean, 2),
                             "median": _r(d.median, 2), "p90": _r(d.p90, 2)}
                            for d in [an.pay_days, *an.pay_days_payer]],
        "ar_aging": None if ag is None else {
            "as_of": iso(ag.as_of), "total_dollars": _d(ag.total),
            "buckets": [{"days": lab, "claims": n, "dollars": _d(c)}
                        for lab, n, c in zip(ag.labels, ag.counts, ag.cents, strict=True)],
            "days_in_ar": _r(ag.days_in_ar, 2), "mean_age_days": _r(ag.mean_age, 2),
            "over_90_share": _r(ag.over90_share), "unaged_dollars": _d(ag.unaged_cents),
            "unmatched_dollars": _d(ag.unmatched_cents)},
        "underpayment": [{"payer": u.payer, "compared": u.compared, "underpaid": u.underpaid,
                          "expected_dollars": _d(u.expected), "allowed_dollars": _d(u.allowed),
                          "shortfall_dollars": _d(u.shortfall)} for u in an.under],
        "worklist": [worklist_dict(w) for w in an.worklist],
        "rarcs": [{"code": k, "claims": v, "meaning": RARC.get(k, "")} for k, v in an.rarcs],
        "plbs": [{"file": p.file, "row": p.row, "provider": p.provider,
                  "entries": [{"reason": r, "dollars": _d(c)} for r, c in p.entries]}
                 for p in an.plbs],
        "flags": [flag_dict(f) for f in an.flags],
    }
    return json.dumps(doc, indent=2) + "\n"


def worklist_dict(w: WorkItem) -> dict[str, object]:
    return {"rank": w.rank, "claim_id": w.claim_id, "payer": w.payer, "dept": w.dept,
            "code": w.code, "carc": w.carc, "category": w.category,
            "preventable": w.preventable, "denied_dollars": _d(w.denied),
            "open_dollars": _d(w.open_cents), "recoverability": w.recoverability,
            "score_dollars": _d(w.score), "age_days": w.age_days,
            "appeal_status": w.appeal_status}


def _csv(cols: list[str], rows: list[list[object]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def group_csv(groups: list[Group], name: str) -> str:
    return _csv([name, "claims", "billed", "denied_claims", "denial_rate_count", "denied",
                 "denial_rate_dollars", "final_denied", "recovered", "preventable_denied",
                 "appealed", "decided", "overturned"],
                [[g.key, g.claims, plain_money(g.billed), g.denied_claims,
                  "" if g.rate_count is None else f"{g.rate_count:.4f}",
                  plain_money(g.denied_cents),
                  "" if g.rate_dollars is None else f"{g.rate_dollars:.4f}",
                  plain_money(g.final_cents), plain_money(g.recovered_cents),
                  plain_money(g.preventable_cents), g.appealed, g.decided, g.overturned]
                 for g in groups])


def payer_summary_csv(an: Analysis) -> str:
    return group_csv(an.payers, "payer")


def carc_summary_csv(an: Analysis) -> str:
    return group_csv(an.carcs, "carc")


def worklist_csv(an: Analysis) -> str:
    return _csv(["rank", "claim_id", "payer", "dept", "code", "carc", "category", "preventable",
                 "denied", "open", "recoverability", "score", "age_days", "appeal_status"],
                [[w.rank, w.claim_id, w.payer, w.dept, w.code, w.carc, w.category,
                  "yes" if w.preventable else "no", plain_money(w.denied),
                  plain_money(w.open_cents), f"{w.recoverability:.2f}", plain_money(w.score),
                  "" if w.age_days is None else w.age_days, w.appeal_status]
                 for w in an.worklist])


def aging_csv(an: Analysis) -> str:
    ag = an.aging
    if ag is None:
        return _csv(["payer"], [])
    rows = [["(all payers)", *(plain_money(c) for c in ag.cents), plain_money(sum(ag.cents))]]
    rows += [[p, *(plain_money(c) for c in cs), plain_money(sum(cs))]
             for p, cs in ag.by_payer.items()]
    return _csv(["payer", *ag.labels, "total"], rows)


def underpayments_csv(an: Analysis) -> str:
    return _csv(["claim_id", "payer", "code", "expected_allowed", "allowed", "shortfall"],
                [[u.claim_id, u.payer, u.code, plain_money(u.expected), plain_money(u.allowed),
                  plain_money(u.shortfall)] for u in an.under_claims])


def flags_csv(flags: list[Flag]) -> str:
    return _csv(["id", "rule", "severity", "file", "row", "claim_id", "message"],
                [[f.id, f.rule, f.severity, f.file, f.row, f.claim_id, f.message]
                 for f in flags])


def claims_csv(an: Analysis) -> str:
    def row(c: Claim) -> list[object]:
        return [c.claim_id, c.source, c.payer_label, plain_money(c.billed),
                plain_money(c.allowed), plain_money(c.paid), iso(c.service_date),
                iso(c.submit_date), iso(c.paid_date), c.dept, c.code, c.primary_carc,
                an.policy.category_of(c.primary_carc) if c.denied else "",
                "yes" if c.denied else "no", plain_money(c.denied_cents),
                plain_money(c.recovered_cents), plain_money(c.net_denied), c.appeal_status,
                c.appeal_outcome, "yes" if c.is_open_denial else "no"]

    return _csv(["claim_id", "source", "payer", "billed", "allowed", "paid", "service_date",
                 "submit_date", "paid_date", "dept", "code", "primary_carc", "category",
                 "denied", "denied_amount", "recovered", "net_denied", "appeal_status",
                 "appeal_outcome", "open_denial"], [row(c) for c in an.claims])
