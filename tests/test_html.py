import re
from pathlib import Path

import pytest
from helpers import denied_claim, paid_claim, policy, run

from denial_lab.analysis import analyze
from denial_lab.html_report import to_html
from denial_lab.loader import load_dataset
from denial_lab.quality import RULES

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def html():
    ds = load_dataset(ROOT / "examples" / "demo")
    return to_html(analyze(ds, ds.policy.as_of))


def test_document_shell(html):
    assert html.startswith("<!doctype html>")
    assert '<html lang="en">' in html and "<title>Denial lab: " in html
    assert 'name="viewport"' in html


def test_self_contained_no_external_references(html):
    assert not re.search(r"<script[^>]+src=", html)
    assert "<link" not in html and "@import" not in html
    assert not re.search(r"""(src|href)\s*=\s*["']https?:""", html)
    assert "url(http" not in html
    assert set(re.findall(r"https?://[^\s\"'<>)]+", html)) <= {"http://www.w3.org/2000/svg"}


def test_text_is_escaped():
    cs = [denied_claim("X<1>", payer="Pay<b>&er"), paid_claim("<script>x")]
    out = to_html(run(cs, policy(org_name="Test <b>&Co")))
    assert "Test &lt;b&gt;&amp;Co" in out and "<b>&Co" not in out
    assert "Pay&lt;b&gt;&amp;er" in out and "X&lt;1&gt;" in out


@pytest.mark.parametrize("section", ["overview", "denials", "ar", "worklist", "flags"])
def test_sections_and_nav(html, section):
    assert f'<section id="{section}"' in html and f'href="#{section}"' in html


@pytest.mark.parametrize("rule", list(RULES))
def test_rule_table_lists_every_rule(html, rule):
    assert f'<td class="mono">{rule}</td>' in html


def test_charts_present(html):
    assert html.count("<svg") == 3
    for label in ("Denial rate by payer", "Denied dollars by category", "A/R aging by bucket"):
        assert f'aria-label="{label}"' in html


def test_filters_wired(html):
    assert 'id="wfilter"' in html and 'id="rfilter"' in html and 'data-rule="DL002"' in html


def test_dark_mode_and_theme_toggle(html):
    assert "prefers-color-scheme:dark" in html and 'id="theme"' in html
    assert "backdrop-filter" in html


def test_tiles_and_notes(html):
    assert "Initial denial rate" in html and "illustrative and partial" in html


def test_no_balances_or_contracts_shows_notes():
    out = to_html(run([denied_claim("A"), paid_claim("B")]))
    assert "No balances.csv" in out and "No contracts.csv" in out and out.count("<svg") == 2


def test_html_is_deterministic():
    ds = load_dataset(ROOT / "examples" / "demo")
    an = analyze(ds, ds.policy.as_of)
    assert to_html(an) == to_html(an)


def test_no_em_dash_in_output(html):
    assert chr(0x2014) not in html


def test_headers_scoped_and_charts_scroll(html):
    assert '<th>' not in html and '<th class="n">' not in html and '<th scope="col"' in html
    assert html.count('<div class="scroll"><svg class="chart"') == 3
    assert '* category mapped as preventable' in html
