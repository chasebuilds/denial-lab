"""The generator is seeded, deterministic, and matches the committed examples byte for byte."""

import csv
import io
import random
import re
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

from denial_lab.analysis import analyze
from denial_lab.cli import write_outputs
from denial_lab.demo import (
    AS_OF,
    END,
    N_CLAIMS,
    PAYERS,
    PLANTED,
    POLICY_TOML,
    SEED,
    START,
    generate,
    write_demo,
)
from denial_lab.loader import load_dataset
from denial_lab.quality import RULES
from denial_lab.x12 import parse_835

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "demo"
INPUTS = sorted(p.relative_to(EX).as_posix() for p in EX.rglob("*")
                if p.is_file() and "out" not in p.relative_to(EX).parts)
OUTPUTS = ["report.txt", "report.json", "payer_summary.csv", "carc_summary.csv", "worklist.csv",
           "aging.csv", "underpayments.csv", "flags.csv", "claims_normalized.csv", "report.html"]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo") / "demo"
    write_demo(d)
    write_outputs(d, d / "out")
    return d


@pytest.fixture(scope="module")
def files():
    return generate(SEED)


@pytest.fixture(scope="module")
def ds():
    return load_dataset(EX)


@pytest.fixture(scope="module")
def an(ds):
    return analyze(ds, ds.policy.as_of)


def test_generate_is_deterministic(files):
    assert generate(SEED) == files


def test_other_seed_gives_other_data(files):
    assert generate(SEED + 1)["claims.csv"] != files["claims.csv"]


def test_default_seed_value():
    assert SEED == 20261205


def test_generate_does_not_touch_global_random():
    random.seed(5)
    before = random.random()
    random.seed(5)
    generate(SEED)
    assert random.random() == before


def test_committed_input_list_is_complete():
    assert len(INPUTS) == 39
    assert {"claims.csv", "appeals.csv", "balances.csv", "contracts.csv", "policy.toml"} <= set(
        INPUTS)


@pytest.mark.parametrize("name", INPUTS)
def test_inputs_match_committed(demo, name):
    assert (demo / name).read_bytes() == (EX / name).read_bytes()


@pytest.mark.parametrize("name", OUTPUTS)
def test_outputs_match_committed(demo, name):
    assert (demo / "out" / name).read_bytes() == (EX / "out" / name).read_bytes()


def test_html_example_matches(demo):
    assert (demo / "out" / "report.html").read_bytes() == (
        ROOT / "docs" / "example-report.html").read_bytes()


def test_policy_text_matches_constant():
    assert (EX / "policy.toml").read_text(encoding="utf-8") == POLICY_TOML


def test_generate_keys_are_the_committed_files(files):
    assert sorted(files) == INPUTS


@pytest.mark.parametrize("rule,n", sorted(PLANTED.items()))
def test_each_rule_fires_exactly_the_planted_number_of_times(an, rule, n):
    assert sum(f.rule == rule for f in an.flags) == n


def test_planted_rules_cover_every_rule():
    assert set(PLANTED) == set(RULES)


def test_flag_total_equals_plan(an):
    assert len(an.flags) == sum(PLANTED.values())


def test_no_unplanted_flags(an):
    assert Counter(f.rule for f in an.flags) == Counter(PLANTED)


def test_window_constants():
    assert START < END < AS_OF and AS_OF == date(2026, 12, 1) and N_CLAIMS == 1100


def test_claim_ids_look_synthetic(ds):
    assert all(re.fullmatch(r"C\d{6}", c.claim_id) for c in ds.claims)


def test_payers_are_fake_names(ds):
    names = {c.payer for c in ds.claims}
    assert names <= {p.name for p in PAYERS} | {""}
    assert all(re.fullmatch(r"Payer [A-F]", n) for n in names if n)


def test_six_payers_in_three_formats():
    assert [p.kind for p in PAYERS] == ["835", "835", "835", "csv", "csv", "csv-bare"]


def test_835_files_use_three_separator_styles(demo):
    seen = set()
    for p in (demo / "remits").glob("*.835"):
        seen.add(parse_835(p.read_text(encoding="utf-8"), p.name).separators)
    assert seen == {("*", ":", "~"), ("|", ">", "~"), ("+", ":", "'")}


def test_835_files_have_a_106_char_isa(demo):
    for p in (demo / "remits").glob("*.835"):
        text = p.read_text(encoding="utf-8")
        assert text.startswith("ISA") and text[105] in "~'"


def test_no_patient_names_or_real_ids_in_835(demo):
    text = " ".join(p.read_text(encoding="utf-8") for p in (demo / "remits").glob("*.835"))
    ids = set(re.findall(r"XX.0*(\d+)", text))
    assert ids == {"1"} or ids <= {"0000000001", "1"}
    assert set(re.findall(r"NM1.QC.1.(\w+).(\w+)", text)) == {("SYNTH", "PATIENT")}


def test_csv_header(files):
    assert files["claims.csv"].splitlines()[0] == (
        "claim_id,payer,billed,allowed,paid,service_date,submit_date,paid_date,dept,cpt,drg,"
        "carc,status,appeal_status,appeal_outcome,recovered")


def test_csv_round_trips(files):
    rows = list(csv.DictReader(io.StringIO(files["claims.csv"])))
    assert len(rows) > 500 and "\r" not in files["claims.csv"]


def test_both_sources_are_used(an):
    assert an.totals["claims_835"] > 400 and an.totals["claims_csv"] > 400


def test_dropped_claims_are_the_planted_ones(an):
    assert an.totals["dropped"] == 4


def test_denial_rate_is_plausible(an):
    t = an.totals
    assert 0.08 < t["denied_claims"] / t["claims"] < 0.15


def test_every_category_present(an):
    assert {g.key for g in an.categories} == {
        "eligibility", "authorization", "coding", "medical_necessity", "timely_filing",
        "duplicate", "cob", "other"}


def test_planted_payer_patterns(an):
    cats = {}
    for c in an.claims:
        for carc, _ in c.denial_parts:
            cats.setdefault(c.payer, Counter())[an.policy.category_of(carc)] += 1
    assert cats["Payer B"].most_common(1)[0][0] in ("authorization", "medical_necessity")
    rates = {g.key: g.rate_count for g in an.payers}
    assert max(rates, key=rates.get) == "Payer D"


def test_underpayment_pattern_found_for_planted_payers(an):
    flagged = {u.payer for u in an.under if u.underpaid > 5}
    assert flagged == {"Payer B", "Payer E"}


def test_clean_payers_have_no_underpayment(an):
    assert {u.payer: u.underpaid for u in an.under}["Payer A"] == 0


def test_plb_present_in_four_files(ds):
    assert len(ds.plbs) == 4 and {p.entries[0][0] for p in ds.plbs} == {"WO", "L6", "FB"}


def test_appeals_exist_with_every_outcome(an):
    assert {c.appeal_outcome for c in an.claims} >= {"overturned", "partial", "upheld"}


def test_open_worklist_is_substantial(an):
    assert an.totals["open_denials"] > 40 and len(an.worklist) == 25


def test_aging_has_every_bucket(an):
    assert all(n > 0 for n in an.aging.counts)


def test_policy_override_applies(an):
    assert an.policy.category_of("242") == "eligibility"
    assert an.policy.preventable_of("119") is False


def test_reports_name_no_local_path(demo):
    for n in OUTPUTS:
        assert not re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]", (demo / "out" / n).read_text(
            encoding="utf-8"))
