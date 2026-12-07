from datetime import date

import pytest
from helpers import (
    adj,
    claim,
    clp,
    denied_claim,
    era,
    paid_claim,
    parse,
    policy,
    rules,
    run,
    simple_claim,
)

from denial_lab.model import Dataset, Plb, Problem
from denial_lab.quality import IGNORED_RULES, RULES, check


def flags_of(*claims, **kw):
    return run(list(claims), **kw).flags


def test_rule_table_shape():
    assert list(RULES) == [f"DL{i:03d}" for i in range(1, 11)]
    assert IGNORED_RULES == {"DL004"}
    for title, sev, left in RULES.values():
        assert title and sev in ("error", "warning") and left in ("yes", "no", "if unusable")


@pytest.mark.parametrize("rule", list(RULES))
def test_clean_data_has_no_flag(rule):
    an = run([paid_claim("A"), paid_claim("B"), denied_claim("C")])
    assert rule not in rules(an)


def test_835_clean_claim_has_no_flags():
    r = parse(era(simple_claim()))
    assert run(r.claims).flags == []


# DL001
def test_dl001_clp_vs_svc_billed():
    text = era(simple_claim()).replace("SVC*HC:71046*100.00", "SVC*HC:71046*110.00")
    assert rules(run(parse(text).claims)) == ["DL001"]


def test_dl001_clp_vs_svc_paid():
    c = parse(era(simple_claim())).claims[0]
    c.services[0].paid += 500
    assert "DL001" in rules(run([c]))


@pytest.mark.parametrize("off,hit", [(0, False), (1, False), (2, True), (500, True)])
def test_dl001_tolerance_in_cents(off, hit):
    c = parse(era(simple_claim())).claims[0]
    c.services[0].billed += off
    assert ("DL001" in rules(run([c]))) is hit


def test_dl001_not_for_claims_without_lines():
    assert "DL001" not in rules(run([paid_claim("A")]))


# DL002
@pytest.mark.parametrize("paid,hit", [(6000, False), (6001, False), (6002, True), (5000, True)])
def test_dl002_balance(paid, hit):
    c = claim("A", billed=10000, paid=paid, adjs=[adj("CO", "45", 3000), adj("PR", "2", 1000)])
    assert ("DL002" in rules(run([c]))) is hit


def test_dl002_message_has_numbers():
    c = claim("A", billed=10000, paid=6000, adjs=[adj("CO", "45", 3000)])
    f = flags_of(c)[0]
    assert "100.00" in f.message and "30.00" in f.message and "60.00" in f.message


def test_dl002_skipped_for_bare_codes():
    c = claim("A", billed=10000, paid=1, adjs=[adj("CO", "45", None)])
    assert "DL002" not in rules(run([c]))


def test_dl002_skipped_for_csv_without_codes():
    assert "DL002" not in rules(run([claim("A", billed=10000, paid=5000)]))


def test_dl002_checked_for_835_with_no_cas():
    c = claim("A", billed=10000, paid=5000, source="835")
    assert "DL002" in rules(run([c]))


def test_dl002_uses_policy_tolerance():
    c = claim("A", billed=10000, paid=5000, adjs=[adj("CO", "45", 4900)])
    assert "DL002" in rules(run([c])) and "DL002" not in rules(
        run([c], policy(balance_tol=100)))


def test_dl002_sums_claim_and_line_adjustments():
    c = parse(era([clp("A", billed="100.00", paid="50.00", pr=""),
                   ["CAS", "CO", "45", "20.00", "1"],
                   ["SVC", "HC:A", "100.00", "50.00"],
                   ["CAS", "CO", "97", "30.00", "1"]])).claims[0]
    assert "DL002" not in rules(run([c]))


# DL003
@pytest.mark.parametrize("code,hit", [("45", False), ("50", False), ("999", True), ("A9", True),
                                      ("2", False)])
def test_dl003_unknown_carc(code, hit):
    c = claim("A", billed=10000, paid=0, adjs=[adj("CO", code, 10000)])
    assert ("DL003" in rules(run([c]))) is hit


def test_dl003_one_flag_per_distinct_code_per_claim():
    c = claim("A", billed=10000, paid=0, adjs=[adj("CO", "999", 5000), adj("PR", "999", 2500),
                                              adj("CO", "888", 2500)])
    assert rules(run([c])).count("DL003") == 2


def test_dl003_extra_codes_from_policy():
    c = claim("A", billed=10000, paid=0, adjs=[adj("CO", "999", 10000)])
    assert "DL003" not in rules(run([c], policy(extra_carc={"999": "ok"})))


# DL004
def test_dl004_duplicate_keeps_first_and_drops_rest():
    a, b = paid_claim("A"), paid_claim("A", billed=20000)
    an = run([a, b, paid_claim("B")])
    assert rules(an) == ["DL004"] and len(an.claims) == 2 and an.claims[0].billed == 10000
    assert an.totals["dropped"] == 1


def test_dl004_message_names_the_first_copy():
    a, b = paid_claim("A"), paid_claim("A")
    b.file, b.row = "y.csv", 9
    assert "x.csv:2" in flags_of(a, b)[0].message


def test_dl004_three_copies_two_flags():
    assert rules(run([paid_claim("A")] * 3)) == ["DL004", "DL004"]


def test_dl004_duplicates_do_not_raise_other_flags():
    bad = claim("A", billed=10000, paid=999)
    bad.adjustments = [adj("CO", "999", 100)]
    assert rules(run([paid_claim("A"), bad])) == ["DL004"]


# DL005
@pytest.mark.parametrize("status,paid,hit", [("denied", 100, True), ("denied", 0, False),
                                             ("paid", 100, False), ("", 100, False)])
def test_dl005(status, paid, hit):
    c = claim("A", billed=10000, paid=paid, status=status)
    assert ("DL005" in rules(run([c]))) is hit


def test_dl005_from_835_status_4():
    text = era([clp("A", "4", billed="100.00", paid="40.00", pr=""),
                ["CAS", "CO", "50", "60.00", "1"]])
    an = run(parse(text).claims)
    assert rules(an) == ["DL005"]


# DL006
@pytest.mark.parametrize("paid,hit", [(-1, True), (0, False), (1, False), (-10000, True)])
def test_dl006(paid, hit):
    assert ("DL006" in rules(run([claim("A", paid=paid)]))) is hit


def test_dl006_negative_line():
    c = parse(era(simple_claim())).claims[0]
    c.services[0].paid = -5
    assert "DL006" in rules(run([c]))


# DL007
D = date


@pytest.mark.parametrize("svc,sub,paid,hit", [
    (D(2026, 1, 1), D(2026, 1, 3), D(2026, 2, 1), False),
    (D(2026, 1, 3), D(2026, 1, 3), D(2026, 1, 3), False),
    (D(2026, 1, 5), D(2026, 1, 3), D(2026, 2, 1), True),
    (D(2026, 1, 1), D(2026, 3, 3), D(2026, 2, 1), True),
    (D(2026, 3, 1), None, D(2026, 2, 1), True),
    (None, D(2026, 3, 1), D(2026, 2, 1), True),
    (None, None, None, False), (D(2026, 1, 1), None, None, False)])
def test_dl007(svc, sub, paid, hit):
    c = claim("A", service_date=svc, submit_date=sub, paid_date=paid)
    assert ("DL007" in rules(run([c]))) is hit


def test_dl007_one_flag_per_claim():
    c = claim("A", service_date=D(2026, 5, 1), submit_date=D(2026, 4, 1), paid_date=D(2026, 3, 1))
    assert rules(run([c])).count("DL007") == 1


# DL008
def test_dl008_plb():
    plb = Plb("a.835", 20, "P1", D(2026, 12, 31), (("WO", 1250), ("L6", -200)))
    ds = Dataset([paid_claim("A")], plbs=[plb])
    _, flags, _ = check(ds)
    assert [f.rule for f in flags] == ["DL008"] and "review" in flags[0].message
    assert "12.50" in flags[0].message and flags[0].claim_id == ""


def test_dl008_through_the_parser():
    text = era([clp(billed="100.00", paid="100.00"), ["PLB", "P", "20261231", "WO:R", "5.00"]])
    r = parse(text)
    ds = Dataset(r.claims, plbs=r.plbs)
    assert [f.rule for f in check(ds)[1]] == ["DL008"]


# DL009
def test_dl009_from_problems():
    ds = Dataset([paid_claim("A")], problems=[Problem("f", 3, "A", "bad thing", True)])
    flags = check(ds)[1]
    assert [(f.rule, f.file, f.row, f.claim_id) for f in flags] == [("DL009", "f", 3, "A")]


def test_dl009_malformed_835_cases():
    text = era([clp("A", billed="x"), clp("B"), ["CAS", "CO", "45", "1.00", "1", "97"]],
               se_count=2)
    r = parse(text)
    ds = Dataset(r.claims, problems=r.problems)
    assert [f.rule for f in check(ds)[1]].count("DL009") == 3


# DL010
@pytest.mark.parametrize("payer,hit", [("", True), ("  ", True), ("Payer A", False)])
def test_dl010(payer, hit):
    assert ("DL010" in rules(run([claim("A", payer=payer)]))) is hit


def test_dl010_claim_kept_with_label():
    an = run([claim("A", payer="")])
    assert an.claims[0].payer_label == "(missing)" and an.payers[0].key == "(missing)"


# ids and ordering
def test_ids_are_sequential_per_rule_and_sorted_by_rule():
    cs = [claim("A", payer=""), claim("B", paid=-1, payer=""), claim("C", payer="")]
    an = run(cs)
    assert [f.id for f in an.flags] == ["DL006-001", "DL010-001", "DL010-002", "DL010-003"]


def test_severity_comes_from_the_rule_table():
    an = run([claim("A", paid=-1, payer=""), claim("B", status="denied", paid=5)])
    for f in an.flags:
        assert f.severity == RULES[f.rule][1]


def test_flag_has_location():
    f = flags_of(claim("A", payer=""))[0]
    assert (f.file, f.row, f.claim_id) == ("x.csv", 2, "A")


def test_reversal_and_correction_do_not_double_count():
    text = era([clp("A", "4", billed="100.00", paid="0.00", pr=""), ["CAS", "CO", "50", "100.00"],
                clp("A", "22", billed="-100.00", paid="0.00", pr=""),
                ["CAS", "CO", "50", "-100.00"],
                clp("A", "1", billed="100.00", paid="60.00", pr=""), ["CAS", "CO", "45", "40.00"]])
    r = parse(text)
    an = run(r.claims)
    assert [c.status for c in an.claims] == ["processed"] and an.claims[0].paid == 6000
    assert an.totals["claims"] == 1 and an.totals["denied_claims"] == 0
    assert an.totals["reversals"] == 2 and an.totals["dropped"] == 0
    assert "DL004" not in rules(an)


def test_lone_reversal_is_left_out_but_still_flagged():
    an = run([paid_claim("A"), claim("B", billed=10000, paid=-6000, status="reversal")])
    assert [c.claim_id for c in an.claims] == ["A"] and an.totals["reversals"] == 1
    assert "DL006" in rules(an)


def test_cr_group_is_not_a_denial():
    c = claim("A", billed=10000, paid=6000, adjs=[adj("CO", "45", 4000), adj("CR", "16", 500)])
    assert not c.denied
