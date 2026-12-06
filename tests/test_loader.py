from datetime import date

import pytest
from helpers import clp, era, simple_claim

from denial_lab.loader import (
    InputError,
    load_claims_csv,
    load_dataset,
    load_policy,
    norm,
    parse_carc_field,
    parse_date_strict,
)

HEAD = "claim_id,payer,billed,allowed,paid,service_date,submit_date,paid_date,dept,cpt,carc"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def one(tmp_path, row, head=HEAD):
    return load_claims_csv(write(tmp_path, "claims.csv", head + chr(10) + row + chr(10)))


@pytest.mark.parametrize("text,want", [
    ("CO-45:300.00", [("CO", "45", 30000)]), ("97", [("", "97", None)]),
    ("CO-45:300.00;CO-97:150.00", [("CO", "45", 30000), ("CO", "97", 15000)]),
    ("pr-2:20", [("PR", "2", 2000)]), ("97;45;2", [("", "97", None), ("", "45", None),
                                                  ("", "2", None)]),
    ("CO-A1:1.00", [("CO", "A1", 100)]), ("co-45", [("CO", "45", None)]),
    ("97, 45", [("", "97", None), ("", "45", None)]), ("", []), ("  ", []),
    ("CO-45:$1000.00", [("CO", "45", 100000)]), ("OA-23:0.00", [("OA", "23", 0)])])
def test_parse_carc_field_ok(text, want):
    adjs, bad = parse_carc_field(text)
    assert [(a.group, a.carc, a.amount) for a in adjs] == want and bad == []


@pytest.mark.parametrize("tok", ["ZZ-45:1.00", "CO-4500", "CO-45:abc", "hello", "CO-:5",
                                 "12345"])
def test_parse_carc_field_bad(tok):
    adjs, bad = parse_carc_field(tok)
    assert adjs == [] and bad == [tok]


def test_parse_carc_field_mixed():
    adjs, bad = parse_carc_field("CO-45:1.00;nope;97")
    assert len(adjs) == 2 and bad == ["nope"]


def test_csv_basic_row(tmp_path):
    cl, pr = one(tmp_path, "C1,Payer A,100.00,60.00,60.00,2026-01-01,2026-01-03,2026-02-01,"
                 "ED,99285,CO-45:40.00")
    c = cl[0]
    assert pr == [] and c.source == "csv" and c.file == "claims.csv" and c.row == 2
    assert (c.billed, c.allowed, c.paid, c.code, c.dept) == (10000, 6000, 6000, "99285", "ED")
    assert (c.service_date, c.submit_date, c.paid_date) == (
        date(2026, 1, 1), date(2026, 1, 3), date(2026, 2, 1))
    assert c.adjustments[0].amount == 4000


@pytest.mark.parametrize("alias", ["Claim ID", "ClaimNumber", "claim_no", "ID"])
def test_claim_id_aliases(tmp_path, alias):
    cl, _ = load_claims_csv(write(tmp_path, "c.csv", f"{alias},Billed{chr(10)}X1,5.00{chr(10)}"))
    assert cl[0].claim_id == "X1"


@pytest.mark.parametrize("alias,field", [
    ("DOS", "service_date"), ("Date of Service", "service_date"),
    ("Submitted Date", "submit_date"), ("Bill Date", "submit_date"),
    ("Denied Date", "paid_date"), ("Remit Date", "paid_date"),
    ("Paid/Denied Date", "paid_date")])
def test_date_aliases(tmp_path, alias, field):
    p = write(tmp_path, "c.csv", f"claim_id,billed,{alias}{chr(10)}X1,5.00,2026-03-04{chr(10)}")
    assert getattr(load_claims_csv(p)[0][0], field) == date(2026, 3, 4)


@pytest.mark.parametrize("alias", ["Department", "Dept", "Service Area"])
def test_dept_aliases(tmp_path, alias):
    p = write(tmp_path, "c.csv", f"claim_id,billed,{alias}{chr(10)}X1,5.00,Lab{chr(10)}")
    assert load_claims_csv(p)[0][0].dept == "Lab"


def test_drg_wins_over_cpt(tmp_path):
    p = write(tmp_path, "c.csv", f"claim_id,billed,cpt,drg{chr(10)}X1,5.00,99213,470{chr(10)}")
    assert load_claims_csv(p)[0][0].code == "470"


def test_combined_code_column(tmp_path):
    p = write(tmp_path, "c.csv", f"claim_id,billed,cpt_drg{chr(10)}X1,5.00,93000{chr(10)}")
    assert load_claims_csv(p)[0][0].code == "93000"


def test_blank_paid_is_zero(tmp_path):
    cl, pr = one(tmp_path, "C1,P,100.00,,,,,,,,")
    assert cl[0].paid == 0 and cl[0].allowed is None and pr == []


@pytest.mark.parametrize("billed,paid", [("n/a", "1"), ("1", "abc"), ("", "1")])
def test_bad_amounts_drop_the_row(tmp_path, billed, paid):
    cl, pr = one(tmp_path, f"C1,P,{billed},,{paid},,,,,,")
    assert cl == [] and pr[0].dropped and pr[0].claim_id == "C1" and pr[0].row == 2


def test_bad_allowed_keeps_the_row(tmp_path):
    cl, pr = one(tmp_path, "C1,P,10.00,zz,5.00,,,,,,")
    assert len(cl) == 1 and cl[0].allowed is None and "allowed" in pr[0].message


@pytest.mark.parametrize("col", ["service_date", "submit_date", "paid_date"])
def test_bad_date_keeps_row_and_flags(tmp_path, col):
    p = write(tmp_path, "c.csv", f"claim_id,billed,{col}{chr(10)}X1,5.00,13/45/2026{chr(10)}")
    cl, pr = load_claims_csv(p)
    assert getattr(cl[0], col) is None and len(pr) == 1 and not pr[0].dropped


def test_bad_carc_token_is_a_problem(tmp_path):
    cl, pr = one(tmp_path, "C1,P,10.00,,5.00,,,,,,CO-45:5.00;junk")
    assert len(cl[0].adjustments) == 1 and "junk" in pr[0].message


def test_status_and_appeal_fields_normalized(tmp_path):
    p = write(tmp_path, "c.csv", "claim_id,billed,status,appeal_status,appeal_outcome,recovered"
              + chr(10) + "X1,5.00,Denied,In Progress,Overturned,$2.50" + chr(10))
    c = load_claims_csv(p)[0][0]
    assert (c.status, c.appeal_status, c.appeal_outcome, c.recovered) == (
        "denied", "in_progress", "overturned", 250)


def test_blank_lines_skipped_and_line_numbers_kept(tmp_path):
    nl = chr(10)
    p = write(tmp_path, "c.csv", f"claim_id,billed{nl}A,1.00{nl},{nl}B,2.00{nl}")
    cl, _ = load_claims_csv(p)
    assert [(c.claim_id, c.row) for c in cl] == [("A", 2), ("B", 4)]


def test_blank_claim_id_is_an_error(tmp_path):
    p = write(tmp_path, "c.csv", f"claim_id,billed{chr(10)},1.00{chr(10)}")
    with pytest.raises(InputError, match="line 2: claim_id is blank"):
        load_claims_csv(p)


@pytest.mark.parametrize("head", ["claim_id,payer", "billed,payer", "x,y"])
def test_missing_required_column(tmp_path, head):
    with pytest.raises(InputError, match="needs a"):
        load_claims_csv(write(tmp_path, "c.csv", head + chr(10) + "1,2" + chr(10)))


def test_empty_file(tmp_path):
    with pytest.raises(InputError, match="empty"):
        load_claims_csv(write(tmp_path, "c.csv", ""))


def test_utf8_bom_header(tmp_path):
    p = tmp_path / "c.csv"
    p.write_bytes(b"\xef\xbb\xbfclaim_id,billed\nX1,1.00\n")
    assert load_claims_csv(p)[0][0].claim_id == "X1"


def test_norm():
    assert norm("Claim ID") == "claimid" and norm("Paid/Denied Date") == "paiddenieddate"


def test_parse_date_strict():
    assert parse_date_strict("2026-12-01", "x") == date(2026, 12, 1)
    with pytest.raises(InputError, match="--as-of"):
        parse_date_strict("soon", "--as-of")


def make_folder(tmp_path):
    (tmp_path / "remits").mkdir()
    (tmp_path / "remits" / "b.835").write_text(era(simple_claim("B1")), encoding="utf-8")
    (tmp_path / "remits" / "a.835").write_text(era([clp("A1")]), encoding="utf-8")
    write(tmp_path, "claims.csv", f"claim_id,billed,paid,payer{chr(10)}C1,50.00,20.00,Payer Z"
          + chr(10))
    return tmp_path


def test_folder_loads_835_sorted_then_csv(tmp_path):
    ds = load_dataset(make_folder(tmp_path))
    assert [c.claim_id for c in ds.claims] == ["A1", "B1", "C1"]
    assert ds.files == ["a.835", "b.835", "claims.csv"]


def test_remits_in_top_folder_work(tmp_path):
    (tmp_path / "x.era").write_text(era([clp("A1")]), encoding="utf-8")
    assert load_dataset(tmp_path).claims[0].claim_id == "A1"


def test_single_835_file(tmp_path):
    p = tmp_path / "one.835"
    p.write_text(era(simple_claim()), encoding="utf-8")
    ds = load_dataset(p)
    assert len(ds.claims) == 1 and ds.files == ["one.835"]


def test_single_csv_file(tmp_path):
    p = write(tmp_path, "mine.csv", f"claim_id,billed{chr(10)}A,1.00{chr(10)}")
    ds = load_dataset(p)
    assert ds.claims[0].source == "csv" and ds.files == ["mine.csv"]


def test_missing_path(tmp_path):
    with pytest.raises(InputError, match="does not exist"):
        load_dataset(tmp_path / "nope")


def test_folder_without_inputs(tmp_path):
    with pytest.raises(InputError, match="no remit files"):
        load_dataset(tmp_path)


def test_side_tables(tmp_path):
    d = make_folder(tmp_path)
    write(d, "appeals.csv", f"claim_id,appeal_status,appeal_outcome,recovered{chr(10)}"
          f"C1,closed,overturned,10.00{chr(10)}ZZ,closed,upheld,{chr(10)}")
    write(d, "balances.csv", f"claim_id,balance{chr(10)}C1,5.00{chr(10)}C1,2.50{chr(10)}")
    write(d, "contracts.csv", f"payer,code,expected_allowed{chr(10)}Payer Z,99213,$55.00"
          + chr(10))
    ds = load_dataset(d)
    c = next(c for c in ds.claims if c.claim_id == "C1")
    assert (c.appeal_status, c.appeal_outcome, c.recovered) == ("closed", "overturned", 1000)
    assert ds.balances == {"C1": 750}
    assert ds.contracts == {("Payer Z", "99213"): 5500}


@pytest.mark.parametrize("name,text,msg", [
    ("balances.csv", "claim_id,x\nA,1\n", "needs claim_id and balance"),
    ("balances.csv", "claim_id,balance\nA,zz\n", "line 2"),
    ("contracts.csv", "payer,code\nA,1\n", "needs payer"),
    ("contracts.csv", "payer,code,expected_allowed\nA,1,zz\n", "line 2"),
    ("appeals.csv", "x,y\n1,2\n", "needs a claim_id")])
def test_bad_side_tables(tmp_path, name, text, msg):
    d = make_folder(tmp_path)
    write(d, name, text)
    with pytest.raises(InputError, match=msg):
        load_dataset(d)


def test_policy_file_found_next_to_data(tmp_path):
    d = make_folder(tmp_path)
    write(d, "policy.toml", 'org_name = "Test Co"' + chr(10))
    assert load_dataset(d).policy.org_name == "Test Co"


def test_explicit_policy_must_exist(tmp_path):
    with pytest.raises(InputError, match="does not exist"):
        load_dataset(make_folder(tmp_path), tmp_path / "missing.toml")


def pol(tmp_path, text):
    return load_policy(write(tmp_path, "p.toml", text))


def test_policy_defaults():
    p = load_policy(None)
    assert (p.top_n, p.ar_lookback_days, p.underpay_tol, p.balance_tol) == (25, 90, 0.02, 1)
    assert p.as_of is None and p.categories == {}


def test_policy_values(tmp_path):
    p = pol(tmp_path, """org_name = "X"
as_of = 2026-12-01
[flags]
balance_tolerance = 0.05
[analysis]
top_n = 5
ar_lookback_days = 60
underpay_tolerance = 0.1
[categories]
"242" = "eligibility"
[preventable]
coding = false
[carc_preventable]
"50" = true
[recoverability]
coding = 0.5
[carc]
"B9" = "Extra"
""")
    assert p.as_of == date(2026, 12, 1) and p.balance_tol == 5 and p.top_n == 5
    assert p.ar_lookback_days == 60 and p.underpay_tol == 0.1
    assert p.category_of("242") == "eligibility" and p.category_of("50") == "medical_necessity"
    assert p.preventable_of("16") is False and p.preventable_of("50") is True
    assert p.recoverability_of("16") == 0.5 and p.known("B9") and p.known("45")
    assert not p.known("999")


@pytest.mark.parametrize("text,msg", [
    ("nope = 1", "unknown key 'nope'"), ("[flags]\nx = 1", "unknown key 'x' in .flags."),
    ("[analysis]\ntop_n = 0", "top_n"), ("[analysis]\nar_lookback_days = 0", "lookback"),
    ("[analysis]\nunderpay_tolerance = 2", "underpay"),
    ('[categories]\n"1" = "bogus"', "not one of"), ("[preventable]\nbogus = true", "category"),
    ("[preventable]\ncoding = 1", "true/false"), ("[recoverability]\ncoding = 2", "0 to 1"),
    ("[recoverability]\nbogus = 0.5", "category"),
    ('[carc_preventable]\n"50" = 1', "true or false"),
    ("as_of = 'soon'", "as_of"), ("org_name = ", "cannot read policy")])
def test_policy_errors(tmp_path, text, msg):
    with pytest.raises(InputError, match=msg):
        pol(tmp_path, text)


def test_category_default_for_unknown_code():
    p = load_policy(None)
    assert p.category_of("999") == "other" and p.preventable_of("999") is False
