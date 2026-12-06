import csv
import io
import json
import re
from pathlib import Path

import pytest

from denial_lab.analysis import analyze
from denial_lab.loader import load_dataset
from denial_lab.quality import RULES
from denial_lab.reports import (
    aging_csv,
    carc_summary_csv,
    claims_csv,
    flags_csv,
    flags_text,
    payer_summary_csv,
    table,
    to_json,
    to_text,
    underpayments_csv,
    usd,
    worklist_csv,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def an():
    ds = load_dataset(ROOT / "examples" / "demo")
    return analyze(ds, ds.policy.as_of)


@pytest.fixture(scope="module")
def doc(an):
    return json.loads(to_json(an))


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_usd_and_table():
    assert usd(None) == "-" and usd(123456) == "$1,234.56" and usd(-5) == "$-0.05"
    t = table(["A", "B"], [["x", "1"], ["yy", "22"]])
    assert len(t) == 3 and t[0].split() == ["A", "B"]
    assert table(["A"], []) == ["  A"]


@pytest.mark.parametrize("section", [
    "Summary", "Denials by payer", "Denials by CARC category", "Denials by CARC",
    "Denials by department", "Denials by CPT or DRG", "Appeals and recovery",
    "Preventable vs not", "Days to payment", "A/R aging at", "Underpayment vs contract",
    "Rework worklist", "Remark codes seen", "Flags ("])
def test_text_sections(an, section):
    assert f"\n{section}" in to_text(an)


def test_text_says_synthetic_and_illustrative(an):
    t = to_text(an)
    assert "Synthetic data only" in t and "illustrative and partial" in t
    assert "X12 and WPC" in t


def test_text_limit(an):
    assert "more (use the flags command)" in to_text(an, 5)
    assert "more (use the flags command)" not in to_text(an, None)


def test_flags_text_empty():
    assert flags_text([]) == "No flags.\n"


@pytest.mark.parametrize("key", [
    "tool", "org", "as_of", "totals", "payers", "categories", "carcs", "departments", "codes",
    "months", "appeals", "preventable", "days_to_payment", "ar_aging", "underpayment",
    "worklist", "rarcs", "plbs", "flags"])
def test_json_keys(doc, key):
    assert key in doc


def test_json_totals_are_dollars_not_cents(doc, an):
    assert doc["totals"]["billed_cents"] == an.totals["billed_cents"] / 100
    assert doc["totals"]["claims"] == an.totals["claims"]


def test_json_flags_match(doc, an):
    assert len(doc["flags"]) == len(an.flags)
    assert {f["rule"] for f in doc["flags"]} == set(RULES)


def test_json_is_stable(an):
    assert to_json(an) == to_json(an)


def test_payer_csv_columns_and_rows(an):
    r = rows(payer_summary_csv(an))
    assert len(r) == len(an.payers) and r[0]["payer"] == an.payers[0].key
    assert float(r[0]["denial_rate_count"]) <= 1


def test_carc_csv(an):
    r = rows(carc_summary_csv(an))
    assert r[0]["carc"] == an.carcs[0].key and len(r) == len(an.carcs)


def test_worklist_csv_is_ranked(an):
    r = rows(worklist_csv(an))
    assert [int(x["rank"]) for x in r] == list(range(1, len(r) + 1))
    scores = [float(x["score"]) for x in r]
    assert scores == sorted(scores, reverse=True)


def test_aging_csv(an):
    r = rows(aging_csv(an))
    assert r[0]["payer"] == "(all payers)" and "120+" in r[0]
    assert sum(float(x["total"]) for x in r[1:]) == pytest.approx(float(r[0]["total"]))


def test_underpayments_csv(an):
    r = rows(underpayments_csv(an))
    assert len(r) == len(an.under_claims) > 0
    assert all(float(x["shortfall"]) > 0 for x in r)


def test_flags_csv(an):
    r = rows(flags_csv(an.flags))
    assert len(r) == len(an.flags) and r[0]["id"] == "DL001-001"


def test_claims_csv(an):
    r = rows(claims_csv(an))
    assert len(r) == len(an.claims)
    assert {x["source"] for x in r} == {"835", "csv"}
    assert sum(x["open_denial"] == "yes" for x in r) == an.totals["open_denials"]


def test_csv_files_use_unix_newlines(an):
    for text in (payer_summary_csv(an), worklist_csv(an), flags_csv(an.flags)):
        assert "\r" not in text


def test_no_cents_floats_leak_into_csv(an):
    text = payer_summary_csv(an) + worklist_csv(an)
    assert not re.search(r"\d\.\d{3,}(?!\d*%)", worklist_csv(an))
    assert text


def test_empty_aging_csv():
    from helpers import paid_claim, run

    assert aging_csv(run([paid_claim("A")])).strip() == "payer"
