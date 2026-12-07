from datetime import date

import pytest
from helpers import clp, era, isa, parse, simple_claim

from denial_lab.x12 import read_isa, split_segments

NL = chr(10)
SEPS = [("*", ":", "~"), ("|", ">", "~"), ("+", ":", "'"), ("*", "<", NL),
        ("~", ":", NL), ("!", "#", "$")]


@pytest.mark.parametrize("elem,sub,term", SEPS)
def test_separators_come_from_isa(elem, sub, term):
    text = era(simple_claim(sub=sub), elem=elem, sub=sub, term=term, newline=term != NL)
    r = parse(text)
    assert r.separators == (elem, sub, term)
    assert len(r.claims) == 1 and not r.problems
    c = r.claims[0]
    assert (c.billed, c.paid, c.code, c.dept) == (10000, 6000, "71046", "Radiology")


@pytest.mark.parametrize("elem,sub,term", SEPS)
def test_read_isa_positions(elem, sub, term):
    assert read_isa(isa(elem, sub, term)) == (elem, sub, term)


@pytest.mark.parametrize("bad", [
    "", "ISA", "XYZ" + "*" * 120, isa()[:105], "ISA" + "*" * 200,
    isa().replace("*", "A", 1), isa("A", ":", "~"), isa("*", ":", "A")])
def test_read_isa_rejects(bad):
    assert read_isa(bad) is None


def test_isa_with_wrong_element_count_is_rejected():
    assert read_isa(isa().replace("*00501*", "00501*", 1)) is None


@pytest.mark.parametrize("junk", ["", "hello", "ST*835*0001~", "ISA*00~"])
def test_bad_isa_becomes_one_dropped_problem(junk):
    r = parse(junk)
    assert r.claims == [] and len(r.problems) == 1
    assert r.problems[0].dropped and "ISA" in r.problems[0].message


def test_leading_bom_and_whitespace_are_ignored():
    r = parse("﻿ \r\n" + era(simple_claim()))
    assert len(r.claims) == 1 and not r.problems


def test_windows_line_endings():
    r = parse(era(simple_claim()).replace("\n", "\r\n"))
    assert len(r.claims) == 1 and not r.problems


def test_single_line_file():
    r = parse(era(simple_claim(), newline=False))
    assert len(r.claims) == 1 and r.segments > 10


def test_split_segments_drops_empty_pieces():
    sp = split_segments(era(simple_claim()))
    assert sp is not None and all(s for s in sp[1])


def test_header_fields():
    r = parse(era(simple_claim(), payer="Payer Q", pay_date="20260715"))
    assert (r.payer, r.payee, r.trace) == ("Payer Q", "SYNTHETIC HOSPITAL", "TRACE1")
    assert r.pay_date == date(2026, 7, 15)
    c = r.claims[0]
    assert c.payer == "Payer Q" and c.paid_date == date(2026, 7, 15)


def test_dtm_405_is_a_fallback_payment_date():
    body = [["DTM", "405", "20260909"], *simple_claim()]
    text = era(body, pay_date="")
    assert parse(text).claims[0].paid_date == date(2026, 9, 9)


@pytest.mark.parametrize("code,status", [("1", "processed"), ("2", "processed"),
                                         ("3", "processed"), ("4", "denied"),
                                         ("19", "processed"), ("22", "reversal")])
def test_clp_status_mapping(code, status):
    r = parse(era([clp("C9", code)]))
    assert r.claims[0].status == status


def test_denied_and_reversal_have_no_allowed_amount():
    r = parse(era([clp("A", "4", paid="0.00", pr=""), clp("B", "22", paid="-5.00"),
                   clp("C", "1")]))
    a, b, c = r.claims
    assert a.allowed is None and b.allowed is None and c.allowed == 7000


def test_allowed_is_paid_plus_patient_responsibility():
    r = parse(era([clp("A", paid="60.00", pr="25.50")]))
    assert r.claims[0].allowed == 8550 and r.claims[0].patient_resp == 2550


def test_missing_patient_responsibility():
    r = parse(era([clp("A", pr="")]))
    assert r.claims[0].patient_resp is None and r.claims[0].allowed == 6000


def test_drg_in_clp11():
    r = parse(era([clp("A", drg="470")]))
    assert r.claims[0].code == "470"


def test_service_code_used_when_no_drg():
    r = parse(era(simple_claim()))
    assert r.claims[0].code == "71046" and r.claims[0].services[0].code == "71046"


def test_claim_without_lines_has_claim_level_cas():
    body = [clp(), ["CAS", "CO", "45", "30.00", "1", "97", "10.00", "1"],
            ["CAS", "PR", "1", "0.00", "1"]]
    c = parse(era(body)).claims[0]
    assert c.services == [] and [a.carc for a in c.adjustments] == ["45", "97", "1"]
    assert all(a.level == "claim" for a in c.adjustments)


def test_service_level_cas_attaches_to_its_line():
    body = [clp(), ["SVC", "HC:A", "50.00", "30.00", "", "1"], ["CAS", "CO", "45", "20.00", "1"],
            ["SVC", "HC:B", "50.00", "30.00", "", "1"], ["CAS", "CO", "97", "20.00", "1"]]
    c = parse(era(body)).claims[0]
    assert [s.code for s in c.services] == ["A", "B"]
    assert [a.carc for a in c.services[0].adjustments] == ["45"]
    assert [a.carc for a in c.services[1].adjustments] == ["97"]
    assert c.adjustments == [] and len(c.all_adjustments) == 2
    assert all(a.level == "service" for a in c.all_adjustments)


@pytest.mark.parametrize("group", ["CO", "PR", "OA", "PI", "CR"])
def test_cas_group_codes(group):
    c = parse(era([clp(), ["CAS", group, "16", "5.00", "1"]])).claims[0]
    assert c.adjustments[0].group == group and c.adjustments[0].amount == 500


@pytest.mark.parametrize("group", ["XX", "", "co"])
def test_cas_bad_group_is_a_problem(group):
    r = parse(era([clp(), ["CAS", group, "16", "5.00", "1"]]))
    assert len(r.problems) == 1 and "group" in r.problems[0].message
    assert r.claims[0].adjustments == [] and not r.problems[0].dropped


def test_cas_six_triples():
    parts = ["CAS", "CO"]
    for i, code in enumerate(["45", "97", "16", "50", "96", "119"]):
        parts += [code, f"{i + 1}.00", "1"]
    c = parse(era([clp(), parts])).claims[0]
    assert [a.carc for a in c.adjustments] == ["45", "97", "16", "50", "96", "119"]
    assert sum(a.amount for a in c.adjustments) == 2100


def test_cas_partial_triple_keeps_whole_ones():
    r = parse(era([clp(), ["CAS", "CO", "45", "30.00", "1", "97"]]))
    assert len(r.claims[0].adjustments) == 1 and len(r.problems) == 1
    assert "partial" in r.problems[0].message


def test_cas_bad_amount_skips_only_that_triple():
    r = parse(era([clp(), ["CAS", "CO", "45", "xx", "1", "97", "5.00", "1"]]))
    assert [a.carc for a in r.claims[0].adjustments] == ["97"] and len(r.problems) == 1


def test_svc_fields_and_modifiers():
    c = parse(era([clp(), ["SVC", "HC:99213:25", "100.00", "60.00", "", "2"]])).claims[0]
    s = c.services[0]
    assert (s.code, s.billed, s.paid) == ("99213", 10000, 6000)


def test_svc_without_composite_qualifier():
    c = parse(era([clp(), ["SVC", "99213", "100.00", "60.00"]])).claims[0]
    assert c.services[0].code == "99213"


@pytest.mark.parametrize("billed,paid", [("x", "1.00"), ("1.00", "y"), ("", "1.00"),
                                         ("1.00", "")])
def test_bad_svc_amount_drops_the_claim(billed, paid):
    r = parse(era([clp("A"), ["SVC", "HC:A", billed, paid], clp("B")]))
    assert [c.claim_id for c in r.claims] == ["B"]
    assert r.problems[0].dropped and r.problems[0].claim_id == "A"


@pytest.mark.parametrize("billed,paid", [("12x.00", "1.00"), ("1.00", "n/a"), ("", ""),
                                         ("1.2.3", "1")])
def test_bad_clp_amount_drops_the_claim(billed, paid):
    r = parse(era([clp("A", billed=billed, paid=paid), clp("B")]))
    assert [c.claim_id for c in r.claims] == ["B"]
    assert r.problems[0].dropped and r.problems[0].claim_id == "A"


def test_segments_after_a_dropped_claim_do_not_leak_into_the_next():
    r = parse(era([clp("A", billed="x"), ["CAS", "CO", "45", "9.00", "1"],
                   ["REF", "LU", "Lab"], clp("B")]))
    assert len(r.claims) == 1 and r.claims[0].adjustments == [] and r.claims[0].dept == ""


def test_clp_with_too_few_elements():
    r = parse(era([["CLP", "A", "1"], clp("B")]))
    assert [c.claim_id for c in r.claims] == ["B"] and r.problems[0].dropped


def test_clp_without_claim_id():
    r = parse(era([["CLP", "", "1", "1.00", "1.00"]]))
    assert r.claims == [] and r.problems[0].dropped


@pytest.mark.parametrize("qual,field", [("232", "service_date"), ("050", "submit_date")])
def test_claim_dtm(qual, field):
    c = parse(era([clp(), ["DTM", qual, "20260102"]])).claims[0]
    assert getattr(c, field) == date(2026, 1, 2)


def test_line_service_date_and_claim_fallback():
    c = parse(era([clp(), ["SVC", "HC:A", "1.00", "1.00"], ["DTM", "472", "20260303"]])).claims[0]
    assert c.services[0].service_date == date(2026, 3, 3) and c.service_date == date(2026, 3, 3)


@pytest.mark.parametrize("bad", ["20261345", "abcd", "202601", "2026-13-01"])
def test_bad_dtm_date_is_a_problem_and_none(bad):
    r = parse(era([clp(), ["DTM", "050", bad]]))
    assert r.claims[0].submit_date is None and len(r.problems) == 1
    assert not r.problems[0].dropped


def test_bad_bpr_date_is_a_problem():
    r = parse(era(simple_claim(), pay_date="20269999"))
    assert any("BPR16" in p.message for p in r.problems)


@pytest.mark.parametrize("code,where", [("N30", "claim"), ("M15", "svc")])
def test_lq_remark_codes(code, where):
    body = [clp(), ["LQ", "HE", code]] if where == "claim" else [
        clp(), ["SVC", "HC:A", "1.00", "1.00"], ["LQ", "HE", code]]
    c = parse(era(body)).claims[0]
    got = c.rarcs if where == "claim" else c.services[0].rarcs
    assert got == [code]


def test_lq_other_qualifier_is_ignored():
    c = parse(era([clp(), ["LQ", "RX", "N30"]])).claims[0]
    assert c.rarcs == []


def test_moa_and_mia_remarks():
    body = [clp(), ["MOA", "", "", "MA01", "N4", "", "", ""],
            ["MIA", "0", "", "", "", "MA130"]]
    assert parse(era(body)).claims[0].rarcs == ["MA01", "N4", "MA130"]


def test_ref_other_qualifiers_do_not_set_department():
    c = parse(era([clp(), ["REF", "1L", "X"]])).claims[0]
    assert c.dept == ""


def test_nm1_is_read_but_not_kept():
    body = [clp(), ["NM1", "QC", "1", "SYNTH", "PATIENT", "", "", "", "MI", "P00001"]]
    c = parse(era(body)).claims[0]
    assert "PATIENT" not in repr(c) and "P00001" not in repr(c)


def test_unknown_segments_are_skipped():
    c = parse(era([clp(), ["TS3", "x"], ["AMT", "AU", "5.00"], ["QTY", "ZK", "1"]])).claims[0]
    assert c.claim_id == "C1"


def test_missing_payer_leaves_it_blank():
    c = parse(era([clp()], payer=None)).claims[0]
    assert c.payer == ""


def test_two_claims_in_order_with_rows():
    r = parse(era([clp("A"), clp("B")]))
    assert [c.claim_id for c in r.claims] == ["A", "B"]
    assert r.claims[0].row < r.claims[1].row and r.claims[0].file == "t.835"


def test_claim_row_is_the_clp_segment_number():
    text = era([clp("A")])
    segs = [s for s in text.split("~\n") if s]
    assert r_row(text) == 1 + next(i for i, s in enumerate(segs) if s.startswith("CLP"))


def r_row(text):
    return parse(text).claims[0].row


def test_plb_entries_and_total():
    body = [clp(), ["PLB", "0000000001", "20261231", "WO:REF1", "12.50", "L6:REF2", "-2.00"]]
    r = parse(era(body))
    assert len(r.plbs) == 1
    p = r.plbs[0]
    assert p.provider == "0000000001" and p.fiscal_date == date(2026, 12, 31)
    assert p.entries == (("WO", 1250), ("L6", -200)) and p.total == 1050
    assert len(r.claims) == 1


def test_plb_after_claims_does_not_attach_to_the_claim():
    r = parse(era([clp("A"), ["PLB", "P", "20261231", "FB:R", "5.00"], ["CAS", "CO", "45", "1.00",
                                                                       "1"]]))
    assert r.claims[0].adjustments == [] and len(r.plbs) == 1


def test_plb_before_any_claim():
    r = parse(era([["PLB", "P", "20261231", "WO:R", "5.00"], clp()]))
    assert len(r.plbs) == 1 and len(r.claims) == 1


def test_plb_odd_element_count_is_a_problem():
    r = parse(era([clp(), ["PLB", "P", "20261231", "WO:R"]]))
    assert len(r.problems) == 1 and r.plbs[0].entries == ()


def test_plb_bad_amount_is_a_problem():
    r = parse(era([clp(), ["PLB", "P", "20261231", "WO:R", "zz", "FB:R", "1.00"]]))
    assert r.plbs[0].entries == (("FB", 100),) and len(r.problems) == 1


def test_plb_uses_the_component_separator_from_isa():
    r = parse(era([clp(), ["PLB", "P", "20261231", "WO>R", "5.00"]], elem="|", sub=">"))
    assert r.plbs[0].entries == (("WO", 500),)


def test_se_count_mismatch_is_a_problem():
    r = parse(era(simple_claim(), se_count=3))
    assert len(r.problems) == 1 and "SE01" in r.problems[0].message
    assert len(r.claims) == 1 and not r.problems[0].dropped


@pytest.mark.parametrize("count", ["x", "", "-1"])
def test_se_count_not_a_number(count):
    r = parse(era(simple_claim()).replace("SE*", f"SE*{count}*X*", 1))
    assert any("SE01" in p.message for p in r.problems)


def test_correct_se_count_is_clean():
    assert parse(era(simple_claim() + [clp("D")])).problems == []


def test_non_835_transaction_is_skipped():
    r = parse(era(simple_claim(), st="837"))
    assert r.claims == [] and "not an 835" in r.problems[0].message


def test_no_st_segment():
    text = era(simple_claim()).replace("ST*835*0001~\n", "")
    r = parse(text)
    assert any("no ST" in p.message for p in r.problems)


def test_segment_count_reported():
    assert parse(era([clp()])).segments > 8


def test_claim_without_closing_se_is_still_read():
    text = era(simple_claim())
    text = text[:text.index("SE*")]
    r = parse(text)
    assert len(r.claims) == 1


def test_clp_keeps_file_name():
    assert parse(era([clp()]), "x_2026.835").claims[0].file == "x_2026.835"


def test_cas_quantity_is_optional():
    r = parse(era([clp(), ["CAS", "CO", "45", "30.00"], ["CAS", "CO", "45", "5.00", "", "97",
                                                             "5.00"]]))
    assert not r.problems
    assert [(a.carc, a.amount) for a in r.claims[0].adjustments] == [
        ("45", 3000), ("45", 500), ("97", 500)]


def test_cas_more_than_six_triples_is_a_problem():
    parts = ["CAS", "CO"]
    for _ in range(7):
        parts += ["45", "1.00", "1"]
    r = parse(era([clp(), parts]))
    assert len(r.claims[0].adjustments) == 7 and "six" in r.problems[0].message
