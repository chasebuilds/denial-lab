from datetime import date, timedelta

import pytest
from helpers import AS_OF, adj, claim, denied_claim, paid_claim, policy, run

from denial_lab.model import Dataset


def by_key(groups):
    return {g.key: g for g in groups}


# denial parts
@pytest.mark.parametrize("c,parts,denied", [
    (claim("A", billed=10000, paid=0, allowed=0, adjs=[adj("CO", "50", 10000)]),
     [("50", 10000)], True),
    (paid_claim("A"), [], False),
    (claim("A", billed=10000, paid=6000, allowed=7000,
           adjs=[adj("CO", "45", 2000), adj("CO", "97", 1000), adj("PR", "2", 1000)]),
     [("97", 1000)], True),
    (claim("A", billed=10000, paid=5000, adjs=[adj("PR", "204", 5000)]), [], False),
    (claim("A", billed=10000, paid=0, allowed=0, adjs=[adj("CO", "50", None)]),
     [("50", 10000)], True),
    (claim("A", billed=10000, paid=5000, allowed=5000, adjs=[adj("CO", "50", None)]),
     [("50", 0)], True),
    (claim("A", billed=10000, paid=0, status="denied"), [("", 10000)], True),
    (claim("A", billed=10000, paid=2500, status="denied"), [("", 7500)], True),
    (claim("A", billed=9000, paid=0, allowed=0,
           adjs=[adj("CO", "50", None), adj("CO", "16", None)]),
     [("50", 4500), ("16", 4500)], True),
    (claim("A", billed=10000, paid=0, adjs=[adj("OA", "23", 5000), adj("CO", "45", 5000)]),
     [], False),
    (claim("A", billed=10000, paid=0, adjs=[adj("CO", "50", 0)]), [], False)])
def test_denial_parts(c, parts, denied):
    assert c.denial_parts == parts and c.denied is denied


def test_bare_code_amount_is_what_is_left_after_known_amounts():
    c = claim("A", billed=10000, paid=0, allowed=0, adjs=[adj("PR", "2", 1500),
                                                          adj("CO", "50", None)])
    assert c.denied_cents == 8500


def test_odd_cent_goes_to_last_bare_code():
    c = claim("A", billed=10001, paid=0, allowed=0, adjs=[adj("CO", "50", None),
                                                         adj("CO", "16", None)])
    assert c.denial_parts == [("50", 5000), ("16", 5001)]


def test_primary_carc_is_the_largest_dollar_code():
    c = claim("A", billed=10000, paid=0, adjs=[adj("CO", "16", 2000), adj("CO", "50", 8000)])
    assert c.primary_carc == "50"


def test_primary_carc_tie_takes_the_higher_code_string_consistently():
    c = claim("A", billed=10000, paid=0, adjs=[adj("CO", "16", 5000), adj("CO", "50", 5000)])
    assert c.primary_carc == "50"


# recovery
@pytest.mark.parametrize("rec,net", [(0, 10000), (4000, 6000), (10000, 0), (20000, 0),
                                     (-5, 10000)])
def test_recovery_is_capped_and_never_negative(rec, net):
    c = denied_claim("A", recovered=rec)
    assert c.net_denied == net and c.recovered_cents <= c.denied_cents


@pytest.mark.parametrize("status,outcome,rec,open_", [
    ("", "", 0, True), ("none", "", 0, True), ("filed", "", 0, True), ("pending", "", 0, True),
    ("closed", "overturned", 10000, False), ("closed", "upheld", 0, False),
    ("written_off", "", 0, False), ("pending", "partial", 4000, True),
    ("pending", "upheld", 0, False), ("", "", 10000, False)])
def test_open_denial_rule(status, outcome, rec, open_):
    c = denied_claim("A", appeal_status=status, appeal_outcome=outcome, recovered=rec)
    assert c.is_open_denial is open_


def test_paid_claim_is_not_an_open_denial():
    assert not paid_claim("A").is_open_denial


# totals and groups
def test_group_counts_and_rates():
    cs = [paid_claim("A"), paid_claim("B"), denied_claim("C"), denied_claim("D", cents=5000)]
    an = run(cs)
    g = an.payers[0]
    assert (g.claims, g.denied_claims) == (4, 2)
    assert g.rate_count == 0.5
    assert g.denied_cents == 15000 and g.billed == 10000 * 3 + 5000
    assert g.rate_dollars == pytest.approx(15000 / 35000)
    t = an.totals
    assert t["claims"] == 4 and t["denied_claims"] == 2 and t["denied_cents"] == 15000


def test_readme_rate_example():
    cs = [denied_claim("A", cents=200000), denied_claim("B", cents=250000)]
    cs += [paid_claim(f"P{i}", billed=(3000000 - 450000) // 8) for i in range(8)]
    g = run(cs).payers[0]
    assert g.rate_count == pytest.approx(0.2) and g.denied_cents == 450000
    assert g.rate_dollars == pytest.approx(450000 / (450000 + 8 * 318750))


def test_payers_sorted_by_denied_dollars_then_name():
    cs = [denied_claim("A", "Payer B", cents=100), denied_claim("B", "Payer A", cents=100),
          denied_claim("C", "Payer C", cents=900)]
    assert [g.key for g in run(cs).payers] == ["Payer C", "Payer A", "Payer B"]


def test_payer_with_no_denials_is_listed():
    an = run([paid_claim("A", "Payer Z"), denied_claim("B")])
    g = by_key(an.payers)["Payer Z"]
    assert (g.claims, g.denied_claims, g.denied_cents) == (1, 0, 0)


def test_dept_and_code_groups():
    cs = [denied_claim("A", dept="ED", code="99285"), paid_claim("B", dept="Lab", code="80053"),
          paid_claim("C")]
    an = run(cs)
    assert set(by_key(an.depts)) == {"ED", "Lab", "(none)"}
    assert by_key(an.codes)["99285"].denied_claims == 1 and "(none)" in by_key(an.codes)


def test_months_group_by_service_date():
    cs = [paid_claim("A", service_date=date(2026, 3, 5)),
          paid_claim("B", service_date=date(2026, 3, 30)),
          paid_claim("C", service_date=date(2026, 4, 1)), paid_claim("D")]
    assert [(g.key, g.claims) for g in run(cs).months] == [("(no date)", 1), ("2026-03", 2),
                                                          ("2026-04", 1)]


def test_carc_groups_use_all_claims_as_base():
    cs = [denied_claim("A", carc="50"), denied_claim("B", carc="16"), paid_claim("C"),
          paid_claim("D")]
    g = by_key(run(cs).carcs)["50"]
    assert g.claims == 4 and g.rate_count == 0.25 and g.denied_claims == 1


def test_claim_with_two_codes_counts_under_both_and_dollars_split():
    c = claim("A", billed=10000, paid=0, allowed=0,
              adjs=[adj("CO", "16", 3000), adj("CO", "50", 7000)])
    an = run([c])
    carcs = by_key(an.carcs)
    assert carcs["16"].denied_cents == 3000 and carcs["50"].denied_cents == 7000
    assert carcs["16"].denied_claims == carcs["50"].denied_claims == 1
    cats = by_key(an.categories)
    assert cats["coding"].denied_cents == 3000 and cats["medical_necessity"].denied_cents == 7000


def test_two_codes_in_one_category_count_the_claim_once():
    c = claim("A", billed=10000, paid=0, allowed=0,
              adjs=[adj("CO", "16", 3000), adj("CO", "97", 7000)])
    g = by_key(run([c]).categories)["coding"]
    assert g.denied_claims == 1 and g.denied_cents == 10000


def test_recovery_is_shared_across_codes_in_proportion():
    c = claim("A", billed=10000, paid=0, allowed=0, recovered=5000,
              adjs=[adj("CO", "16", 4000), adj("CO", "50", 6000)])
    carcs = by_key(run([c]).carcs)
    assert carcs["16"].recovered_cents == 2000 and carcs["50"].recovered_cents == 3000


def test_policy_remaps_category():
    an = run([denied_claim("A", carc="242")], policy(categories={"242": "eligibility"}))
    assert by_key(an.categories)["eligibility"].denied_cents == 10000


def test_unknown_code_lands_in_other():
    an = run([denied_claim("A", carc="999")])
    assert "other" in by_key(an.categories)


def test_denial_with_no_code_is_grouped_as_none():
    an = run([claim("A", billed=10000, paid=0, status="denied")])
    assert "(none)" in by_key(an.carcs)


# initial vs final, appeals
def test_initial_vs_final_denials():
    cs = [denied_claim("A", recovered=10000, appeal_status="closed",
                       appeal_outcome="overturned"),
          denied_claim("B", recovered=4000), denied_claim("C"), paid_claim("D")]
    t = run(cs).totals
    assert t["denied_claims"] == 3 and t["final_denied_claims"] == 2
    assert t["denied_cents"] == 30000 and t["final_denied_cents"] == 16000


def test_appeal_stats_hand_example():
    cs = []
    for i, (o, rec) in enumerate([("overturned", 100000), ("overturned", 100000),
                                  ("partial", 100000), ("partial", 100000),
                                  ("upheld", 0), ("upheld", 0)]):
        cs.append(denied_claim(f"D{i}", cents=250000, appeal_status="closed",
                               appeal_outcome=o, recovered=rec))
    a = run(cs).appeals
    assert (a.decided, a.overturned, a.upheld) == (6, 4, 2)
    assert a.overturn_rate == pytest.approx(4 / 6)
    assert a.recovered_cents == 400000


def test_readme_recovery_example():
    cs = [denied_claim("A", cents=900000, appeal_status="closed", appeal_outcome="overturned",
                       recovered=900000),
          denied_claim("B", cents=600000, appeal_status="closed", appeal_outcome="upheld")]
    a = run(cs).appeals
    assert a.recovery_rate == pytest.approx(0.6) and a.denied_cents_decided == 1500000


def test_appeal_rate_and_pending():
    cs = [denied_claim("A", appeal_status="pending"), denied_claim("B"),
          denied_claim("C", appeal_status="closed", appeal_outcome="upheld")]
    a = run(cs).appeals
    assert a.appealed == 2 and a.open_appeals == 1 and a.appeal_rate == pytest.approx(2 / 3)


def test_appeals_empty_rates_are_none():
    a = run([paid_claim("A")]).appeals
    assert a.appeal_rate is None and a.overturn_rate is None and a.recovery_rate is None


def test_group_overturn_rate():
    cs = [denied_claim("A", appeal_status="closed", appeal_outcome="overturned"),
          denied_claim("B", appeal_status="closed", appeal_outcome="upheld")]
    assert run(cs).payers[0].overturn_rate == 0.5


# preventable
def test_preventable_split_by_default_mapping():
    cs = [denied_claim("A", carc="16"), denied_claim("B", carc="50", cents=5000)]
    assert run(cs).preventable == (10000, 5000)


def test_preventable_overrides():
    cs = [denied_claim("A", carc="16"), denied_claim("B", carc="50")]
    p = policy(preventable={"coding": False, "medical_necessity": True})
    assert run(cs, p).preventable == (10000, 10000)
    p2 = policy(carc_preventable={"16": False})
    assert run(cs, p2).preventable == (0, 20000)


def test_group_preventable_dollars():
    an = run([denied_claim("A", carc="16"), denied_claim("B", carc="50")])
    assert an.payers[0].preventable_cents == 10000


# payment days
def test_days_to_payment():
    cs = [paid_claim(f"P{i}", submit_date=date(2026, 3, 1),
                     paid_date=date(2026, 3, 1) + timedelta(days=d))
          for i, d in enumerate([2, 3, 4, 5, 10])]
    d = run(cs).pay_days
    assert (d.n, d.median) == (5, 4) and d.p90 == pytest.approx(8)


def test_negative_and_missing_dates_are_excluded():
    cs = [paid_claim("A", submit_date=date(2026, 3, 5), paid_date=date(2026, 3, 1)),
          paid_claim("B", submit_date=date(2026, 3, 1)), paid_claim("C")]
    assert run(cs).pay_days.n == 0 and run(cs).pay_days.median is None


def test_days_by_payer():
    cs = [paid_claim("A", "Payer B", submit_date=date(2026, 3, 1), paid_date=date(2026, 3, 11)),
          paid_claim("B", "Payer A", submit_date=date(2026, 3, 1), paid_date=date(2026, 3, 3))]
    assert [(d.key, d.median) for d in run(cs).pay_days_payer] == [("Payer A", 2),
                                                                  ("Payer B", 10)]


# aging
def aging_run(balances, claims, pol=None):
    return run(claims, pol, balances=balances).aging


@pytest.mark.parametrize("age,idx", [(0, 0), (30, 0), (31, 1), (60, 1), (61, 2), (90, 2),
                                     (91, 3), (120, 3), (121, 4), (400, 4)])
def test_bucket_edges(age, idx):
    c = paid_claim("A", submit_date=AS_OF - timedelta(days=age))
    ag = aging_run({"A": 1000}, [c])
    assert ag.cents[idx] == 1000 and sum(ag.cents) == 1000 and ag.counts[idx] == 1


def test_no_balances_no_aging():
    assert run([paid_claim("A")]).aging is None


def test_future_submit_date_counts_as_age_zero():
    c = paid_claim("A", submit_date=AS_OF + timedelta(days=5))
    assert aging_run({"A": 100}, [c]).cents[0] == 100


def test_service_date_used_when_no_submit_date():
    c = paid_claim("A", service_date=AS_OF - timedelta(days=100))
    assert aging_run({"A": 100}, [c]).cents[3] == 100


def test_unaged_and_unmatched_balances():
    ag = aging_run({"A": 100, "ZZ": 250}, [paid_claim("A")])
    assert ag.unaged_cents == 100 and ag.unmatched_cents == 250 and ag.total == 350
    assert sum(ag.cents) == 0 and ag.mean_age is None


def test_days_in_ar_hand_example():
    cs = [paid_claim("A", billed=27000000, submit_date=AS_OF - timedelta(days=10))]
    ag = aging_run({"A": 9000000}, cs)
    assert ag.days_in_ar == pytest.approx(30.0)


def test_days_in_ar_window_excludes_old_claims():
    cs = [paid_claim("A", billed=10000, submit_date=AS_OF - timedelta(days=200))]
    assert aging_run({"A": 5000}, cs).days_in_ar is None


def test_aging_by_payer_and_over90_share():
    cs = [paid_claim("A", "Payer A", submit_date=AS_OF - timedelta(days=100)),
          paid_claim("B", "Payer B", submit_date=AS_OF - timedelta(days=10))]
    ag = aging_run({"A": 300, "B": 100}, cs)
    assert ag.by_payer["Payer A"][3] == 300 and ag.by_payer["Payer B"][0] == 100
    assert ag.over90_share == pytest.approx(0.75)
    assert ag.mean_age == pytest.approx((100 * 300 + 10 * 100) / 400)


# underpayment
def under(claims, contracts, **kw):
    return run(claims, policy(**kw), contracts=contracts)


def test_underpayment_hand_example():
    c = paid_claim("A", code="99285", billed=100000)
    c.paid = c.allowed = 90000
    an = under([c], {("Payer A", "99285"): 100000})
    assert an.under[0].underpaid == 1 and an.under[0].shortfall == 10000
    assert an.under_claims[0].claim_id == "A"


@pytest.mark.parametrize("allowed,hit", [(100000, False), (98001, False), (98000, False),
                                         (97999, True), (50000, True), (120000, False)])
def test_underpayment_tolerance(allowed, hit):
    c = paid_claim("A", code="X")
    c.allowed = allowed
    an = under([c], {("Payer A", "X"): 100000})
    assert bool(an.under_claims) is hit


def test_underpayment_skips_denied_unpaid_unknown_and_multiline():
    from denial_lab.model import Service

    d = denied_claim("D", code="X")
    z = paid_claim("Z", code="X")
    z.paid = 0
    u = paid_claim("U", code="Q")
    m = paid_claim("M", code="X")
    m.allowed = 1
    m.services = [Service("X", 1, 1), Service("Y", 1, 1)]
    n = paid_claim("N", code="X")
    n.allowed = None
    an = under([d, z, u, m, n], {("Payer A", "X"): 100000})
    assert an.under == [] and an.under_claims == []


def test_underpayment_table_sorted_by_shortfall():
    a, b = paid_claim("A", "Payer A", code="X"), paid_claim("B", "Payer B", code="X")
    a.allowed, b.allowed = 1000, 500
    an = under([a, b], {("Payer A", "X"): 5000, ("Payer B", "X"): 5000})
    assert [u.payer for u in an.under] == ["Payer B", "Payer A"]


def test_underpayment_tolerance_policy():
    c = paid_claim("A", code="X")
    c.allowed = 9000
    assert under([c], {("Payer A", "X"): 10000}, underpay_tol=0.2).under_claims == []


# worklist
def test_worklist_score_example():
    c = denied_claim("A", carc="16", cents=310000)
    w = run([c]).worklist[0]
    assert w.score == 248000 and w.recoverability == 0.8 and w.category == "coding"


def test_worklist_ranks_by_score_then_claim_id():
    cs = [denied_claim("B", carc="16", cents=1000), denied_claim("A", carc="16", cents=1000),
          denied_claim("C", carc="50", cents=5000), denied_claim("D", carc="29", cents=100000)]
    an = run(cs)
    assert [w.claim_id for w in an.worklist] == ["D", "C", "A", "B"]
    assert [w.rank for w in an.worklist] == [1, 2, 3, 4]


def test_worklist_uses_net_open_dollars():
    c = denied_claim("A", carc="16", cents=10000, recovered=4000, appeal_status="pending")
    w = run([c]).worklist[0]
    assert w.open_cents == 6000 and w.denied == 10000 and w.score == 4800


def test_worklist_excludes_closed_upheld_and_written_off():
    cs = [denied_claim("A", appeal_status="closed"), denied_claim("B", appeal_outcome="upheld"),
          denied_claim("C", appeal_status="written_off"), denied_claim("D")]
    an = run(cs)
    assert [w.claim_id for w in an.worklist] == ["D"] and an.open_worklist_total == 1


def test_worklist_top_n():
    cs = [denied_claim(f"D{i:02d}") for i in range(10)]
    an = run(cs, policy(top_n=3))
    assert len(an.worklist) == 3 and an.open_worklist_total == 10
    assert an.totals["open_denials"] == 10


def test_worklist_age_from_paid_then_submit_date():
    a = denied_claim("A", paid_date=AS_OF - timedelta(days=10), submit_date=AS_OF - timedelta(
        days=40))
    b = denied_claim("B", submit_date=AS_OF - timedelta(days=40))
    ws = {w.claim_id: w for w in run([a, b]).worklist}
    assert ws["A"].age_days == 10 and ws["B"].age_days == 40
    assert run([denied_claim("C")]).worklist[0].age_days is None


def test_worklist_recoverability_from_policy():
    p = policy(recoverability={"medical_necessity": 0.1})
    assert run([denied_claim("A", carc="50")], p).worklist[0].score == 1000


def test_rarc_counts():
    a, b = denied_claim("A"), denied_claim("B")
    a.rarcs, b.rarcs = ["N30", "N30"], ["N30", "M15"]
    assert run([a, b]).rarcs == [("N30", 2), ("M15", 1)]


def test_empty_dataset_is_safe():
    an = Dataset([])
    from denial_lab.analysis import analyze

    out = analyze(an, AS_OF)
    assert out.totals["claims"] == 0 and out.payers == [] and out.worklist == []
