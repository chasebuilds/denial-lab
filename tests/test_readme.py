"""README claims are backed by real output: hand-worked numbers, sample block, links."""

import re
from pathlib import Path

import pytest
from helpers import adj, claim, clp, era, isa, parse

from denial_lab.analysis import analyze
from denial_lab.cli import build_parser
from denial_lab.loader import load_dataset
from denial_lab.model import Policy
from denial_lab.quality import IGNORED_RULES, RULES
from denial_lab.reports import to_text
from denial_lab.stats import median, percentile

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
ALLOWED_URLS: set[str] = set()
ALLOWED_PREFIXES = ("https://github.com/chasebuilds/", "https://img.shields.io/",
                    "https://chasebuilds.github.io/")


@pytest.fixture(scope="module")
def demo():
    ds = load_dataset(ROOT / "examples" / "demo")
    return analyze(ds, ds.policy.as_of)


def test_first_line():
    assert README.splitlines()[0] == "# denial-lab"


@pytest.mark.parametrize("heading", [
    "## Quickstart", "## Input", "## Policy file", "## How the measures are built", "## Flags",
    "## Hand-worked examples", "## Sample output", "## Development", "## Honest limits",
    "## License"])
def test_sections_present(heading):
    assert f"\n{heading}\n" in README


@pytest.mark.parametrize("name", ["price-transparency", "readmit-lab", "or-util"])
def test_related_line_links_sibling_repos(name):
    assert f"[{name}](https://github.com/chasebuilds/{name})" in README
    assert "- Related: " in README


def test_percentile_example():
    xs = [2, 3, 4, 5, 10]
    assert median(xs) == 4 and percentile(xs, 90) == pytest.approx(8)
    for s in ("2, 3, 4, 5 and 10", "**4**", "(5 - 1) x 0.9 = 3.6", "**8**"):
        assert s in README


def test_rate_example():
    assert 2 / 10 == 0.2 and 4500 / 30000 == 0.15
    for s in ("2 of 10 claims denied is 20.0% by count", "$4,500 of $30,000", "**15.0%**"):
        assert " ".join(README.split()).find(s) >= 0, s


def test_balancing_example():
    c = claim("A", billed=100000, paid=52000,
              adjs=[adj("CO", "45", 40000), adj("PR", "2", 8000)])
    off = claim("B", billed=100000, paid=54500, adjs=c.adjustments)
    from helpers import run

    assert "DL002" not in [f.rule for f in run([c]).flags]
    f = [f for f in run([off]).flags if f.rule == "DL002"]
    assert f and "25.00" not in f[0].message
    flat = " ".join(README.split())
    for s in ("leaves **520.00**", "off by 25.00 and raises DL002"):
        assert s in flat


def test_separator_example():
    a = parse(era([clp("A")], elem="*", sub=":", term="~"))
    b = parse(era([clp("A")], elem="|", sub=">", term="~"))
    assert len(isa()) == 106 and isa()[104] == ":" and isa()[105] == "~"
    assert a.claims[0].billed == b.claims[0].billed and b.separators == ("|", ">", "~")
    assert "ISA16 sits at position 105" in README


def test_appeal_example():
    from helpers import denied_claim, run

    outs = ["overturned", "overturned", "partial", "partial", "upheld", "upheld"]
    cs = [denied_claim(f"D{i}", cents=250000, appeal_status="closed", appeal_outcome=o,
                       recovered=0) for i, o in enumerate(outs)]
    a = run(cs).appeals
    assert round(100 * a.overturn_rate, 1) == 66.7
    assert 9000 / 15000 == 0.6
    for s in ("overturn rate of **66.7%**", "recovery rate is **60.0%**"):
        assert s in " ".join(README.split())


def test_worklist_example():
    from helpers import denied_claim, run

    w = run([denied_claim("A", carc="16", cents=310000)]).worklist[0]
    assert w.score == 248000 and "scores **$2,480.00**" in README


def test_days_in_ar_example():
    assert 270000 / 90 == 3000 and 90000 / 3000 == 30
    assert "days in A/R is **30.0**" in README


def test_underpayment_example():
    from helpers import paid_claim, run

    c = paid_claim("A", code="X")
    c.allowed = 90000
    an = run([c], contracts={("Payer A", "X"): 100000})
    assert an.under_claims[0].shortfall == 10000
    assert "underpaid by **100.00**" in README


def test_demo_totals(demo):
    t, a = demo.totals, demo.appeals
    assert (t["denied_claims"], t["claims"], t["final_denied_claims"]) == (121, 1096, 97)
    assert (a.appealed, a.decided) == (77, 42) and round(100 * a.overturn_rate, 1) == 66.7
    assert a.recovered_cents == 14340000
    d = next(g for g in demo.payers if g.key == "Payer D")
    assert round(100 * d.rate_count, 1) == 16.0
    b = next(u for u in demo.under if u.payer == "Payer B")
    assert (b.underpaid, b.compared, b.shortfall) == (15, 105, 93060)
    w = demo.worklist[0]
    assert (w.claim_id, w.score) == ("C000363", 624000)
    flat = " ".join(README.split())
    for s in ("121 of 1,096", "**11.0%**", "**97**", "(8.9%)", "**66.7%**", "**$143,400.00**",
              "**16.0%**", "15 of 105", "**$930.60**", "C000363", "**$6,240.00**"):
        assert s in flat, s


def test_sample_output_matches_real_report(demo):
    m = re.search(r"<!-- sample-start -->\n```text\n(.*?)```\n<!-- sample-end -->", README, re.S)
    assert m, "sample block missing"
    assert to_text(demo).startswith(m.group(1))


def test_policy_block_matches_demo_policy():
    text = (ROOT / "examples" / "demo" / "policy.toml").read_text(encoding="utf-8")
    block = re.search(r"## Policy file\n\n```toml\n(.*?)```", README, re.S).group(1)
    assert block == text


@pytest.mark.parametrize("rule", list(RULES))
def test_flag_table_lists_every_rule(rule):
    title, sev, left = RULES[rule]
    m = re.search(rf"\| {rule} \| (.*?) \| (error|warning) \| (yes|no|if unusable) \|", README)
    assert m and m.group(1) == title and m.group(2) == sev and m.group(3) == left
    assert (left == "yes") == (rule in IGNORED_RULES)


def test_rule_range_stated():
    assert "`DL001` to `DL010`" in README and len(RULES) == 10


def test_urls_are_allowlisted():
    urls = re.findall(r"https?://[^\s)\]>\"'`]+", README)
    assert urls
    for url in urls:
        assert url in ALLOWED_URLS or url.startswith(ALLOWED_PREFIXES), url


def test_quickstart_commands_exist():
    cmds = set(build_parser()._subparsers._group_actions[0].choices)
    used = set(re.findall(r"^denial-lab (\w+)", README, re.M))
    assert used and used <= cmds and {"report", "flags", "worklist", "demo", "claims"} <= used


@pytest.mark.parametrize("phrase", [
    "synthetic data only", "modeled on the 835", "illustrative code tables",
    "official lists belong to x12 and wpc", "mappings are assumptions",
    "not a billing or compliance tool", "not affiliated",
    "not medical, legal or compliance advice"])
def test_honest_limits_content(phrase):
    limits = " ".join(README.split("## Honest limits")[1].split("## License")[0].lower().split())
    assert phrase in limits


def test_modeled_on_and_illustrative_stated():
    flat = " ".join(README.split())
    assert "modeled on the public X12 835 structure" in flat
    assert "illustrative subset" in flat and "maintained by X12 and the Washington" in flat
    assert "All data in this repository is synthetic" in flat


@pytest.mark.parametrize("word", ["hometown", "my school", "university", "college", "my family",
                                  "athlet", "varsity"])
def test_no_personal_context_in_readme(word):
    assert word not in README.lower()


def test_relative_links_resolve():
    for target in re.findall(r"\]\(([^)#:]+)\)", README):
        assert (ROOT / target).exists(), target


def test_readme_defaults_match_policy_defaults():
    d = Policy()
    assert (d.top_n, d.ar_lookback_days, d.underpay_tol, d.balance_tol) == (25, 90, 0.02, 1)
    for s in ("top_n = 25", "ar_lookback_days = 90", "underpay_tolerance = 0.02",
              "balance_tolerance = 0.01"):
        assert s in README


def test_wording_uses_flags_and_review():
    assert "flag" in README.lower() and "review" in README.lower()
