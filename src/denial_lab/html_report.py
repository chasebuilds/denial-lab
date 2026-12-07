"""Self-contained HTML report: no CDN, no external assets, inline SVG charts."""

from __future__ import annotations

from html import escape

from denial_lab import __version__
from denial_lab.analysis import Analysis, Group
from denial_lab.quality import RULES
from denial_lab.reports import GROUP_HEADERS, NOTE, describe, dist_row, group_row, usd
from denial_lab.util import num, pct

CSS = """
:root{--ink:#2b1d16;--muted:#6f5648;--panel:rgba(255,250,244,.58);--edge:rgba(255,255,255,.7);
--shadow:0 10px 40px rgba(120,60,20,.18);--accent:#c2551f;--accent2:#e08a2c;--ok:#4f8a4b;
--warn:#c98a12;--bad:#b8322a;--track:rgba(80,40,20,.12);--pill:rgba(255,255,255,.55);
--pill-on:#2b1d16;--pill-on-ink:#fff7ef;
--bg:radial-gradient(1200px 700px at 8% 0%,#ffd3a8 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#ffb3a1 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#ffe2a6 0,transparent 60%),
radial-gradient(700px 500px at 0% 90%,#f7b7c8 0,transparent 55%),#fbe9da}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--ink:#f6e8dc;--muted:#c9ab98;
--panel:rgba(40,24,22,.55);--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);
--accent:#ff9a5c;--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;
--track:rgba(255,230,210,.12);--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}}
:root[data-theme=dark]{--ink:#f6e8dc;--muted:#c9ab98;--panel:rgba(40,24,22,.55);
--edge:rgba(255,220,190,.14);--shadow:0 10px 40px rgba(0,0,0,.45);--accent:#ff9a5c;
--accent2:#ffc36b;--ok:#8fd28a;--warn:#ffcf5c;--bad:#ff7a6e;--track:rgba(255,230,210,.12);
--pill:rgba(255,235,220,.08);--pill-on:#ffe3cc;--pill-on-ink:#2b1d16;
--bg:radial-gradient(1200px 700px at 8% 0%,#5a2a1c 0,transparent 60%),
radial-gradient(900px 600px at 95% 10%,#4a1f33 0,transparent 55%),
radial-gradient(1000px 800px at 60% 100%,#55361a 0,transparent 60%),#1d1210}
*{box-sizing:border-box}
html{background:var(--bg);background-attachment:fixed;min-height:100%}
body{margin:0;min-height:100vh;color:var(--ink);background:transparent;
font:15px/1.5 "Segoe UI",system-ui,-apple-system,Roboto,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:24px 16px 48px}
header{display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between;
margin-bottom:18px}
h1{font-size:26px;margin:0;letter-spacing:-.01em}
h2{font-size:18px;margin:0 0 12px}
.sub{color:var(--muted);font-size:13px}
nav{display:flex;flex-wrap:wrap;gap:6px;padding:6px;border-radius:999px;background:var(--panel);
border:1px solid var(--edge);backdrop-filter:blur(16px) saturate(140%);
-webkit-backdrop-filter:blur(16px) saturate(140%);box-shadow:var(--shadow)}
nav a,nav button{border:0;font:inherit;font-size:13px;padding:6px 14px;border-radius:999px;
color:var(--ink);background:transparent;text-decoration:none;cursor:pointer}
nav a.on{background:var(--pill-on);color:var(--pill-on-ink)}
.panel{background:var(--panel);border:1px solid var(--edge);border-radius:22px;padding:20px;
margin-bottom:18px;backdrop-filter:blur(18px) saturate(140%);
-webkit-backdrop-filter:blur(18px) saturate(140%);box-shadow:var(--shadow)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(135px,1fr));gap:12px}
.tile{padding:14px 16px;border-radius:18px;background:var(--pill);border:1px solid var(--edge)}
.tile .k{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.tile .v{font-size:22px;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.tile.hi .v{color:var(--accent)}
.scroll{overflow-x:auto}
.chart{display:block;min-width:520px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:7px 8px;text-align:left;border-bottom:1px solid var(--track);vertical-align:top}
th{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
td.id{white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.sev{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
color:#fff}
.sev.error{background:var(--bad)}.sev.warning{background:var(--warn);color:#2b1d16}
.sig-above{color:var(--bad);font-weight:600}.sig-below{color:var(--ok);font-weight:600}
.note{color:var(--muted);font-size:13px;margin:0 0 10px}
.mono{font-family:Consolas,"Cascadia Mono",ui-monospace,monospace;font-size:12px}
.detail{color:var(--muted);font-size:12px}
.filters{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.filters button{border:1px solid var(--edge);background:var(--pill);color:var(--ink);
border-radius:999px;padding:4px 12px;font:inherit;font-size:12px;cursor:pointer}
.filters button.on{background:var(--pill-on);color:var(--pill-on-ink)}
svg text{fill:var(--ink);font:12px "Segoe UI",system-ui,sans-serif}
svg .muted{fill:var(--muted)}
.legend{display:flex;flex-wrap:wrap;gap:14px;font-size:12px;color:var(--muted);margin-top:8px}
.sw{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;
vertical-align:-1px}
footer{color:var(--muted);font-size:12px;text-align:center;margin-top:24px}
@media (max-width:640px){h1{font-size:21px}.tile .v{font-size:20px}}
"""




JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=['overview','denials','ar','worklist','flags'];
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a)a.classList.toggle('on',x===id);});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function wire(box,table,attr){document.querySelectorAll(box+' button').forEach(function(b){
b.addEventListener('click',function(){var r=b.getAttribute('data-k');
document.querySelectorAll(box+' button').forEach(function(x){x.classList.toggle('on',x===b);});
document.querySelectorAll(table+' tbody tr').forEach(function(tr){
tr.hidden=!(r==='all'||tr.getAttribute(attr)===r);});});});}
wire('#wfilter','#wtable','data-cat');wire('#rfilter','#flagtable','data-rule');
})();
"""


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _tile(k: str, v: str, hi: bool = False) -> str:
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div></div>')


def _tiles(an: Analysis) -> str:
    t, a = an.totals, an.appeals
    n = t["claims"] or 1
    prev_all = an.preventable[0] + an.preventable[1]
    items = [
        ("Claims analyzed", f"{t['claims']:,}", False),
        ("Initial denial rate", pct(t["denied_claims"] / n), True),
        ("Denied dollars", usd(t["denied_cents"]), True),
        ("Final denial rate", pct(t["final_denied_claims"] / n), False),
        ("Final denied dollars", usd(t["final_denied_cents"]), False),
        ("Appeal overturn rate", pct(a.overturn_rate), False),
        ("Recovered on appeal", usd(a.recovered_cents), False),
        ("Preventable share of denied $", pct(an.preventable[0] / prev_all if prev_all else None),
         True),
        ("Median days to payment", num(an.pay_days.median, 0), False),
        ("Days in A/R", "-" if an.aging is None else num(an.aging.days_in_ar), False),
        ("Open denials", f"{t['open_denials']:,} ({usd(t['open_cents'])})", True),
        ("Flags", f"{t['flags']:,}", False),
    ]
    return "".join(_tile(k, v, hi) for k, v, hi in items)


def _hbars(title: str, rows: list[tuple[str, float, str, str]], fmt: str) -> str:
    """Horizontal bar chart: rows of (label, value, css color, tooltip)."""
    top = max([v for _, v, _, _ in rows] + [1e-9])
    left, plot_w, bh = 150, 520, 26
    width, height = left + plot_w + 90, 14 + bh * len(rows)
    summary = "; ".join(f"{label} {fmt.format(v)}" for label, v, _, _ in rows)
    parts = [f'<div class="scroll"><svg class="chart" viewBox="0 0 {width} {height}" '
             f'width="100%" role="img" aria-label="{_e(title)}" '
             f'xmlns="http://www.w3.org/2000/svg"><desc>{_e(summary)}</desc>']
    for i, (label, v, color, tip) in enumerate(rows):
        y = 6 + i * bh
        w = plot_w * v / top
        parts.append(
            f'<text x="{left - 8}" y="{y + 15}" text-anchor="end">{_e(label)}</text>'
            f'<rect x="{left}" y="{y + 2}" width="{max(w, 1):.1f}" height="{bh - 8}" rx="5" '
            f'fill="{color}"><title>{_e(tip)}</title></rect>'
            f'<text x="{left + w + 6:.1f}" y="{y + 15}" class="muted">{_e(fmt.format(v))}</text>')
    parts.append("</svg></div>")
    return "".join(parts)


def _payer_chart(an: Analysis) -> str:
    rows = [(g.key, 100 * (g.rate_count or 0), "var(--accent)",
             f"{g.key}: {g.denied_claims} of {g.claims} claims denied, {usd(g.denied_cents)}")
            for g in sorted(an.payers, key=lambda g: (-(g.rate_count or 0), g.key))]
    return _hbars("Denial rate by payer", rows, "{:.1f}%") + (
        '<p class="note">Share of the payer\'s claims with a denial (initial, by count).</p>')


def _category_chart(an: Analysis) -> str:
    rows = [(g.key + (" *" if an.policy.preventable.get(g.key, False) else ""),
             g.denied_cents / 100,
             "var(--accent)" if an.policy.preventable.get(g.key, False) else "var(--muted)",
             f"{g.key}: {usd(g.denied_cents)} denied, {usd(g.preventable_cents)} preventable")
            for g in an.categories]
    return _hbars("Denied dollars by category", rows, "${:,.0f}") + (
        '<div class="legend"><span><i class="sw" style="background:var(--accent)"></i>'
        '* category mapped as preventable</span><span><i class="sw" '
        'style="background:var(--muted)"></i>not preventable</span></div>')


def _aging_chart(an: Analysis) -> str:
    ag = an.aging
    if ag is None:
        return '<p class="note">No balances.csv, so no A/R snapshot.</p>'
    rows = [(lab, c / 100, "var(--accent2)" if i < 3 else "var(--bad)",
             f"{lab} days: {usd(c)} in {n} claims")
            for i, (lab, c, n) in enumerate(zip(ag.labels, ag.cents, ag.counts, strict=True))]
    return _hbars("A/R aging by bucket", rows, "${:,.0f}") + (
        '<p class="note">Open balance by days since the claim was submitted.</p>')


def _rows(cells: list[list[str]], left: int = 1) -> str:
    return "".join("<tr>" + "".join(
        f'<td class="{"" if i < left else "n"}">{_e(c)}</td>' for i, c in enumerate(r)) + "</tr>"
        for r in cells)


def _group_table(groups: list[Group], name: str, top: int | None = None) -> str:
    head = "".join(f'<th class="n">{_e(h)}</th>' for h in GROUP_HEADERS)
    rows = _rows([[g.key, *group_row(g)] for g in (groups[:top] if top else groups)])
    return (f'<div class="scroll"><table><thead><tr><th>{_e(name)}</th>{head}</tr></thead>'
            f"<tbody>{rows}</tbody></table></div>")


def _carc_table(an: Analysis) -> str:
    head = "".join(f'<th class="n">{_e(h)}</th>' for h in GROUP_HEADERS[1:])
    rows = _rows([[g.key, describe(g.key), *group_row(g)[1:]] for g in an.carcs[:15]], 2)
    return ('<div class="scroll"><table><thead><tr><th>CARC</th><th>Meaning (illustrative)</th>'
            f"{head}</tr></thead><tbody>{rows}</tbody></table></div>")


def _appeals_block(an: Analysis) -> str:
    a = an.appeals
    tiles = "".join([
        _tile("Denied claims", f"{a.denied_claims:,}"),
        _tile("Appealed", f"{a.appealed:,} ({pct(a.appeal_rate, 0)})"),
        _tile("Decided", f"{a.decided:,}"), _tile("Overturn rate", pct(a.overturn_rate), True),
        _tile("Recovered", usd(a.recovered_cents), True),
        _tile("Recovery of decided $", pct(a.recovery_rate)),
        _tile("Appeals still open", f"{a.open_appeals:,}")])
    return f'<div class="tiles">{tiles}</div>'


def _pay_table(an: Analysis) -> str:
    rows = _rows([dist_row(d) for d in [an.pay_days, *an.pay_days_payer]])
    return ('<div class="scroll"><table><thead><tr><th>Payer</th><th class="n">n</th>'
            '<th class="n">Mean</th><th class="n">Median</th><th class="n">P90</th></tr></thead>'
            f"<tbody>{rows}</tbody></table></div>")


def _aging_table(an: Analysis) -> str:
    ag = an.aging
    if ag is None:
        return ""
    head = "".join(f'<th class="n">{_e(h)}</th>' for h in ag.labels)
    rows = _rows([["(all payers)", *(usd(c) for c in ag.cents), usd(sum(ag.cents))],
                  *([p, *(usd(c) for c in cs), usd(sum(cs))] for p, cs in ag.by_payer.items())])
    foot = (f"Total balance {usd(ag.total)}; days in A/R {num(ag.days_in_ar)} "
            f"({an.policy.ar_lookback_days}-day billing window); mean age {num(ag.mean_age)} days; "
            f"over 90 days {pct(ag.over90_share)}.")
    return (f'<div class="scroll"><table><thead><tr><th>Payer</th>{head}<th class="n">Total'
            f'</th></tr></thead><tbody>{rows}</tbody></table></div><p class="note">{_e(foot)}</p>')


def _under_table(an: Analysis) -> str:
    if not an.under:
        return '<p class="note">No contracts.csv, so no underpayment check.</p>'
    rows = _rows([[u.payer, f"{u.compared:,}", f"{u.underpaid:,}", usd(u.expected),
                   usd(u.allowed), usd(u.shortfall)] for u in an.under])
    return ('<div class="scroll"><table><thead><tr><th>Payer</th><th class="n">Compared</th>'
            '<th class="n">Under contract</th><th class="n">Expected $</th>'
            '<th class="n">Allowed $</th><th class="n">Shortfall</th></tr></thead>'
            f"<tbody>{rows}</tbody></table></div>")


def _worklist_table(an: Analysis) -> str:
    cats = sorted({w.category for w in an.worklist})
    buttons = '<button class="on" data-k="all">All</button>' + "".join(
        f'<button data-k="{c}">{_e(c)}</button>' for c in cats)
    rows = "".join(
        f'<tr data-cat="{_e(w.category)}"><td class="n">{w.rank}</td>'
        f'<td class="mono id">{_e(w.claim_id)}</td><td>{_e(w.payer)}</td><td>{_e(w.dept)}</td>'
        f'<td>{_e(w.code)}</td><td class="mono">{_e(w.carc)}</td><td>{_e(w.category)}</td>'
        f'<td>{"yes" if w.preventable else "no"}</td><td class="n">{usd(w.open_cents)}</td>'
        f'<td class="n">{w.recoverability:.2f}</td><td class="n">{usd(w.score)}</td>'
        f'<td class="n">{"-" if w.age_days is None else w.age_days}</td>'
        f"<td>{_e(w.appeal_status)}</td></tr>" for w in an.worklist)
    return (f'<div class="filters" id="wfilter">{buttons}</div><div class="scroll">'
            '<table id="wtable"><thead><tr><th class="n">#</th><th>Claim</th><th>Payer</th>'
            '<th>Dept</th><th>Code</th><th>CARC</th><th>Category</th><th>Preventable</th>'
            '<th class="n">Open $</th><th class="n">Recoverability</th><th class="n">Score</th>'
            '<th class="n">Age (days)</th><th>Appeal</th></tr></thead>'
            f"<tbody>{rows}</tbody></table></div>")


def _rule_table(an: Analysis) -> str:
    rows = []
    for rule, (title, sev, left) in RULES.items():
        n = sum(1 for f in an.flags if f.rule == rule)
        rows.append(f'<tr><td class="mono">{rule}</td><td>{_e(title)}</td>'
                    f'<td><span class="sev {sev}">{sev}</span></td><td>{_e(left)}</td>'
                    f'<td class="n">{n}</td></tr>')
    return ('<div class="scroll"><table><thead><tr><th>Rule</th><th>What</th><th>Severity</th>'
            '<th>Claim left out</th><th class="n">Flags</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _flag_table(an: Analysis) -> str:
    rules = sorted({f.rule for f in an.flags})
    buttons = '<button class="on" data-k="all">All</button>' + "".join(
        f'<button data-k="{r}">{r}</button>' for r in rules)
    rows = "".join(
        f'<tr data-rule="{f.rule}"><td class="mono id">{_e(f.id)}</td>'
        f'<td><span class="sev {f.severity}">{f.severity}</span></td>'
        f'<td>{_e(RULES[f.rule][0])}</td><td class="mono">{_e(f.file)}:{f.row}</td>'
        f'<td class="mono">{_e(f.claim_id)}</td><td class="detail">{_e(f.message)}</td></tr>'
        for f in an.flags)
    return (f'<div class="filters" id="rfilter">{buttons}</div><div class="scroll">'
            '<table id="flagtable"><thead><tr><th>ID</th><th>Severity</th><th>Flag</th>'
            '<th>Where</th><th>Claim</th><th>Detail</th></tr>'
            f'</thead><tbody>{rows}</tbody></table></div>')


def to_html(an: Analysis) -> str:
    t = an.totals
    sub = (f"As of {an.as_of} &middot; {t['claims']:,} claims ({t['claims_835']:,} from 835, "
           f"{t['claims_csv']:,} from CSV) &middot; {t['files']:,} files")
    title = f"Denial lab: {an.org}"
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)}</title>
<style>{CSS}</style>
</head>
<body>
<div class="wrap">
<header>
<div><h1>{_e(title)}</h1><div class="sub">{sub}</div></div>
<nav aria-label="Sections"><a href="#overview" class="on">Overview</a>
<a href="#denials">Denials</a><a href="#ar">A/R</a><a href="#worklist">Worklist</a>
<a href="#flags">Flags</a>
<button id="theme" type="button" aria-label="Toggle theme">Theme</button></nav>
</header>
<main>
<section id="overview">
<div class="panel"><p class="note">{_e(NOTE)}</p><div class="tiles">{_tiles(an)}</div></div>
<div class="panel"><h2>Denial rate by payer</h2>{_payer_chart(an)}</div>
<div class="panel"><h2>Denied dollars by category</h2>{_category_chart(an)}</div>
</section>
<section id="denials">
<div class="panel"><h2>By payer</h2>{_group_table(an.payers, "Payer")}</div>
<div class="panel"><h2>By CARC category</h2>{_group_table(an.categories, "Category")}</div>
<div class="panel"><h2>By reason code (CARC, top 15)</h2>
<p class="note">Rates divide by all claims; a claim with two codes counts under both.</p>
{_carc_table(an)}</div>
<div class="panel"><h2>By department</h2>{_group_table(an.depts, "Department")}</div>
<div class="panel"><h2>By CPT or DRG (top 15)</h2>{_group_table(an.codes, "Code", 15)}</div>
<div class="panel"><h2>Appeals and recovery</h2>{_appeals_block(an)}</div>
<div class="panel"><h2>Days to payment (submit to paid)</h2>{_pay_table(an)}</div>
</section>
<section id="ar">
<div class="panel"><h2>A/R aging</h2>{_aging_chart(an)}{_aging_table(an)}</div>
<div class="panel"><h2>Underpayment vs contract</h2>
<p class="note">Single-code, non-denied claims with a contract rate; underpaid means allowed is
more than {an.policy.underpay_tol * 100:g}% under expected.</p>{_under_table(an)}</div>
</section>
<section id="worklist"><div class="panel"><h2>Rework worklist ({len(an.worklist)} of
{an.open_worklist_total:,} open denials)</h2><p class="note">Ranked by open dollars x
recoverability (a planning weight per category, set in the policy file).</p>
{_worklist_table(an)}</div></section>
<section id="flags"><div class="panel"><h2>Data-quality flags ({len(an.flags)})</h2>
{_rule_table(an)}</div><div class="panel"><h2>Flagged claims and segments</h2>
{_flag_table(an)}</div></section>
</main>
<footer>denial-lab {__version__}. Synthetic data only. Flags are for review; code tables are
illustrative and partial.</footer>
</div>
<script>{JS}</script>
</body>
</html>
"""
    # every th in this report heads a column
    return page.replace("<th>", '<th scope="col">').replace(
        '<th class="n">', '<th scope="col" class="n">')
