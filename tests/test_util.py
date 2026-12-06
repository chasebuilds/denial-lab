from datetime import date

import pytest

from denial_lab.util import fmt_money, iso, num, parse_date, parse_money, pct, plain_money


@pytest.mark.parametrize("text,cents", [
    ("0", 0), ("1", 100), ("1.5", 150), ("1.50", 150), ("1,234.56", 123456), ("$12", 1200),
    ("$1,000.00", 100000), ("-12.50", -1250), ("+3.10", 310), ("(12.50)", -1250), (".5", 50),
    ("5.", 500), ("0.005", 1), ("0.004", 0), ("2.675", 268), ("  7.25 ", 725),
    ("100000000.00", 10000000000)])
def test_parse_money_ok(text, cents):
    assert parse_money(text) == cents


@pytest.mark.parametrize("text", ["", " ", "abc", "12x.00", "1.2.3", "--5", "1e5", "n/a", "$",
                                  "NaN", "inf", "1 000"])
def test_parse_money_bad(text):
    assert parse_money(text) is None


@pytest.mark.parametrize("text,want", [
    ("2026-03-04", date(2026, 3, 4)), ("20260304", date(2026, 3, 4)),
    ("3/4/2026", date(2026, 3, 4)), ("03/04/2026", date(2026, 3, 4)),
    (" 2026-12-31 ", date(2026, 12, 31)), ("2028-02-29", date(2028, 2, 29))])
def test_parse_date_ok(text, want):
    assert parse_date(text) == want


@pytest.mark.parametrize("text", ["", "soon", "2026-13-01", "20261345", "13/45/2026",
                                  "2027-02-29", "26-03-04", "2026/03/04", "2026-3-4", "20260230"])
def test_parse_date_bad(text):
    assert parse_date(text) is None


@pytest.mark.parametrize("cents,text", [
    (0, "0.00"), (5, "0.05"), (100, "1.00"), (123456, "1,234.56"), (-1250, "-12.50"),
    (100000000, "1,000,000.00"), (None, "-"), (-5, "-0.05")])
def test_fmt_money(cents, text):
    assert fmt_money(cents) == text


@pytest.mark.parametrize("cents,text", [(0, "0.00"), (123456, "1234.56"), (-1250, "-12.50"),
                                        (None, ""), (7, "0.07")])
def test_plain_money(cents, text):
    assert plain_money(cents) == text


def test_num_pct_iso():
    assert num(None) == "-" and num(1.234, 2) == "1.23" and num(2) == "2.0"
    assert pct(None) == "-" and pct(0.1234) == "12.3%" and pct(0.5, 0) == "50%"
    assert iso(None) == "" and iso(date(2026, 1, 2)) == "2026-01-02"


@pytest.mark.parametrize("cents", [0, 1, 99, 100, 101, 12345, 99999999, -1, -100, -12345])
def test_money_round_trip(cents):
    assert parse_money(plain_money(cents)) == cents
