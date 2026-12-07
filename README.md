# denial-lab

[![ci](https://github.com/chasebuilds/denial-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/denial-lab/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

A claim denial analyzer for hospital revenue-cycle analysts. Feed it X12 835 remittance files
(electronic remittance advice, ERA), a simpler claims CSV for sites that do not have 835s, or
both. It reads the payment and adjustment detail, then reports denial rate by count and dollars
by payer, reason code (CARC), reason category, department and CPT or DRG; initial versus final
denial after appeals; appeal overturn rate and dollars recovered; which denials look preventable;
days to payment; accounts-receivable (A/R) aging and days in A/R from a balance snapshot; payer
underpayment against an optional contract-rate table; and a ranked worklist of open denials
(dollars x recoverability). It also flags records that look wrong so you can review them before
you trust a number.

**Who it's for:** revenue cycle and denial management analysts who need to see where claims are denied, what gets recovered on appeal, and which open denials to work next.

**All data in this repository is synthetic.** The demo files come from a seeded generator in the
repo. They describe no real patient, hospital, payer or provider, and no protected health
information (PHI) is used, stored or needed. Payers are named "Payer A" to "Payer F"; every
identifier, NPI, routing and account number in the demo is an obvious placeholder. Do not put
real patient data into the demo folders, an issue or a pull request.

![Overview of the claim denials report, light theme](docs/overview-light.png)

![Denials by payer and by CARC category, dark theme](docs/denials-dark.png)

[Live example report](https://chasebuilds.github.io/denial-lab/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo.

- What share of claims are denied at first pass? 11.0% (121 of 1,096 claims), $337,841.00 denied.
- Which payer denies most often? Payer D at 16.0% by claim count; by dollars Payer E leads with $120,433.00 denied.
- What do appeals recover? 77 appeals filed, overturn rate 66.7% of 42 decided, $143,400.00 recovered.
- What is left after appeals? 97 final denials (8.9%), $194,441.00.
- How much of the denied dollars look preventable? $247,273.00 of $337,841.00 (73.2%, using planning-assumption weights).
- What is on the rework list? 68 open denials, $92,187.00.

- Stdlib only at runtime (Python 3.11+). No numpy, no pandas.
- Outputs: text, JSON, CSV, and a self-contained HTML report (no CDN, no external assets).
- Rules are labelled `DL001` to `DL010` so a flag can be cited, filtered and tracked.
- The 835 reader is modeled on the public X12 835 structure (segments, loops, CAS group codes).
  It is not a certified or complete implementation of the standard.
- The reason-code table is a small illustrative subset, paraphrased and partial. The official
  CARC and RARC lists are maintained by X12 and the Washington Publishing Company (WPC); use
  those for anything real, and add codes under `[carc]` in the policy file.
- Related: [price-transparency](https://github.com/chasebuilds/price-transparency), a hospital
  price file checker, [readmit-lab](https://github.com/chasebuilds/readmit-lab), a hospital
  readmissions analyzer, and [or-util](https://github.com/chasebuilds/or-util), an operating room
  utilization analyzer, all built the same way.

## Quickstart

```sh
git clone https://github.com/chasebuilds/denial-lab
cd denial-lab
python -m pip install .

denial-lab demo demo-data                        # writes synthetic inputs + every report
denial-lab report demo-data                      # text report to stdout
denial-lab report demo-data --format html -o report.html
denial-lab report demo-data --format json -o report.json
denial-lab report demo-data --format csv -o payer_summary.csv
denial-lab flags demo-data --rule DL002          # data-quality flags, one rule
denial-lab worklist demo-data --top 10           # open denials ranked for rework
denial-lab claims demo-data -o claims.csv        # one row per claim, 835 and CSV merged
```

`--as-of YYYY-MM-DD` sets the date used for aging and for worklist age (default: `as_of` in the
policy file, else today). `--policy PATH` points at another policy file. Exit code 2 means bad
input, and the message names the file and line.

The committed demo lives in [examples/demo](examples/demo) (inputs) and
[examples/demo/out](examples/demo/out) (every report). The HTML report is
[docs/example-report.html](docs/example-report.html).

## Input

One folder per dataset. A single `.835` file or a claims CSV file also works.

| File | Columns or content | Notes |
|---|---|---|
| `remits/*.835` | X12 835 transactions (also `.edi`, `.x12`, `.era`, or the same files in the top folder) | Optional. Separators are read from the ISA header. |
| `claims.csv` | `claim_id, payer, billed, allowed, paid, service_date, submit_date, paid_date, dept, cpt, drg, carc, status, appeal_status, appeal_outcome, recovered` | Optional. `claim_id` and `billed` must exist as columns; the rest are optional. |
| `appeals.csv` | `claim_id, appeal_status, appeal_outcome, recovered` | Optional. Adds appeal data to claims (835 has none). |
| `balances.csv` | `claim_id, balance` | Optional. The A/R snapshot at the as-of date. |
| `contracts.csv` | `payer, code, expected_allowed` | Optional. Enables the underpayment check. |
| `policy.toml` | see below | Optional; defaults shown below. |

At least one of `remits/` or `claims.csv` must be present. Dates are `YYYY-MM-DD` (X12
`CCYYMMDD` and `M/D/YYYY` also work). Money may carry `$` and commas, and `(12.50)` means
negative. Header matching ignores case and punctuation, and common names are accepted
(`dos`, `charges`, `department`, ...). `carc` is a list separated by `;` of `GROUP-CARC:AMOUNT`
(for example `CO-45:300.00;CO-97:150.00`) or bare codes (`97;45`). Bare codes carry no amounts, so
the balance check (DL002) is skipped for that claim, and a bare denial code on an unpaid claim
takes the billed amount not explained elsewhere. `status` may be `paid`, `partial`, `denied`,
`pending` or `reversal`.

A bad value in a row or segment never stops the run: it becomes a flag. Only a missing path, a
missing required column, a blank `claim_id` or a bad side table raises an error.

### What is read from an 835

| Segment | Used for |
|---|---|
| `ISA` | Element separator (position 4), component separator (ISA16, position 105) and segment terminator (position 106); the header must be 106 characters with 16 elements. The repetition separator (ISA11) is not needed by any segment read here. |
| `GS`, `ST`, `SE` | Envelope; `ST01` must be `835`; `SE01` is checked against the segment count. |
| `BPR`, `TRN` | Payment date (`BPR16`, else `DTM*405`) used as every claim's paid date; trace number. |
| `N1` | `PR` payer name, `PE` payee name. |
| `CLP` | Claim id, status (`4` denied, `22` reversal, any other code processed), billed, paid, patient responsibility, DRG in `CLP11`. |
| `NM1`, `REF*LU` | Patient and rendering provider are read but not kept; `REF*LU` is the department. |
| `DTM` | `232` service date, `050` receipt (submit) date, `472` line service date. |
| `SVC` | Service line: code (`HC:99213`), billed, paid. |
| `CAS` | Group code `CO`, `PR`, `OA`, `PI` or `CR`, then up to six CARC, amount, quantity triples (quantity optional), at claim or service level. |
| `LQ*HE`, `MOA`, `MIA` | Remark codes (RARC). |
| `PLB` | Provider-level adjustments, listed and flagged (DL008). |

Anything else is skipped. This is a reader for analysis, not a validator of the standard.

## Policy file

```toml
org_name = "Synthetic Community Hospital (fictional)"
as_of = 2026-12-01             # A/R snapshot date and the age base for the worklist

[flags]
balance_tolerance = 0.01       # DL001 / DL002: dollars of difference allowed

[analysis]
top_n = 25                     # worklist length
ar_lookback_days = 90          # days in A/R = balance / (billed in this window / days)
underpay_tolerance = 0.02      # flag allowed amounts more than 2% under the contract rate

[categories]                   # CARC -> category overrides
"242" = "eligibility"

[preventable]                  # category -> preventable?
medical_necessity = false

[carc_preventable]             # CARC overrides
"119" = false

[recoverability]               # category -> chance a worked denial is recovered (0 to 1)
coding = 0.80
```

Unknown keys are errors, so a typo does not silently do nothing. `[categories]` remaps a CARC to
a category (`eligibility`, `authorization`, `coding`, `medical_necessity`, `timely_filing`,
`duplicate`, `cob`, `other`). `[preventable]` sets a whole category, `[carc_preventable]` one
code. `[recoverability]` sets the planning weight for a category. `[carc]` adds codes to the
known table so they stop raising DL003. The demo policy remaps CARC 242 to eligibility to show
the override.

## How the measures are built

1. **Claims.** 835 and CSV claims are merged (835 files first, then `claims.csv`). A repeated
   claim id keeps the first copy and flags the rest (DL004). A claim whose amounts cannot be read
   is dropped and flagged (DL009). A reversal (`CLP02` = 22, or status `reversal`) cancels an
   earlier adjudication, so it is not a new claim: it and the earlier copy of that claim id are
   left out of every rate, and a later copy (the correction) is kept without a DL004 flag.
2. **Denial.** A reason-code adjustment counts as a denial when its group is not `PR` (patient
   responsibility) or `CR` (correction and reversal) and its CARC is not a payment mechanic (1, 2, 3 deductible, coinsurance and
   copay; 23 prior payer; 45 contractual write-off; 253 sequestration). Denied dollars are the
   sum of those adjustments. A claim with `CLP02` = 4 or status `denied` and no such adjustment
   counts for the unpaid part. Partial denials count: a claim is denied if any part is.
3. **Rates.** Denial rate by count is denied claims over claims; by dollars it is denied dollars
   over billed. For CARC and category, a claim counts once per code and its dollars are split
   across codes; the rate still divides by all claims.
4. **Initial vs final.** Initial denial is the denial as adjudicated. Final is what remains
   after the dollars recovered on appeal (recovery is capped at the denied amount).
5. **Appeals.** Appealed means `appeal_status` is anything but blank or `none`. Decided means an
   outcome of `overturned`, `partial` or `upheld`. Overturn rate counts `overturned` and
   `partial` over decided. Recovery rate is dollars recovered over the denied dollars on decided
   appeals.
6. **Preventable.** Each denial dollar takes the preventable setting of its CARC (override) or
   category. By default eligibility, authorization, coding, timely filing, duplicate and COB are
   preventable; medical necessity and other are not. It is a mapping you set, not a judgment.
7. **Days to payment.** Paid date minus submit date, for claims with both and not negative.
8. **A/R aging.** From `balances.csv`: age is the as-of date minus the submit date (service date
   if there is none), in buckets 0-30, 31-60, 61-90, 91-120 and 120+. Days in A/R is the total
   balance over the average daily billed amount of claims submitted in the lookback window
   (default 90 days). Balances with no matching claim or no date are shown apart.
9. **Underpayment.** For non-denied claims with a single code, a contract rate for the payer and
   code, and a known allowed amount (paid plus patient responsibility on 835), the claim is
   underpaid when allowed is more than the tolerance (default 2%) under expected. Shortfall is
   expected minus allowed.
10. **Worklist.** Open denials (net denied above zero, appeal not closed or written off, outcome
    not upheld) are ranked by net open dollars x recoverability of the claim's largest-dollar
    denial code. Recoverability is a planning weight per category in the policy, not a measured
    rate.

## Flags

| Rule | Flag | Severity | Claim left out? |
|---|---|---|---|
| DL001 | CLP totals differ from the sum of its SVC lines | error | no |
| DL002 | Adjustments do not balance (billed - adjustments != paid) | error | no |
| DL003 | Reason code (CARC) not in the known table | warning | no |
| DL004 | Duplicate claim id | warning | yes |
| DL005 | Denied claim with a payment | error | no |
| DL006 | Negative paid amount | warning | no |
| DL007 | Dates out of order | warning | no |
| DL008 | PLB provider-level adjustment present | warning | no |
| DL009 | Malformed segment or row | error | if unusable |
| DL010 | Payer missing | warning | no |

A flag says "review this". It does not say the data is wrong. Each flag has an id such as
`DL002-003`, the file and line (segment number for 835), the claim id and a message. A claim left
out of the analysis is a duplicate copy (DL004) or one whose amounts could not be read (DL009).

## Hand-worked examples

These are asserted by `tests/test_readme.py`.

**Percentile.** Days to payment of 2, 3, 4, 5 and 10: the median is **4**. The 90th percentile
sits at position (5 - 1) x 0.9 = 3.6, between 5 and 10, so it is 5 + 0.6 x 5 = **8**.

**Rate by count and dollars.** 2 of 10 claims denied is 20.0% by count. If $4,500 of $30,000
billed was denied, the dollar rate is **15.0%**.

**Balancing a claim.** Billed 1,000.00 less CO-45 400.00 and PR-2 80.00 leaves **520.00**, so a
paid amount of 520.00 balances. A paid amount of 545.00 is off by 25.00 and raises DL002.

**Separators.** In a 106-character ISA header the character after `ISA` is the element
separator, ISA16 sits at position 105 and the next character is the segment terminator. A header
that uses `|`, `>` and `~` is read the same as one that uses `*`, `:` and `~`.

**Appeal overturn.** 6 decided appeals, 4 overturned or partial and 2 upheld, give an overturn
rate of **66.7%**. If $9,000 was recovered on $15,000 of denied dollars in those appeals, the
recovery rate is **60.0%**.

**Worklist score.** An open denial of $3,100.00 in the coding category (recoverability 0.80)
scores **$2,480.00**.

**Days in A/R.** A balance of $90,000 and $270,000 billed over a 90-day window is $3,000 a day,
so days in A/R is **30.0**.

**Underpayment.** Expected 1,000.00 and allowed 900.00 with a 2% tolerance: the line is 20.00
under the 980.00 threshold, so it is underpaid by **100.00**.

**Demo totals.** 121 of 1,096 claims are denied on first adjudication, **11.0%**; **97** remain
denied after appeals (8.9%). 77 denials were appealed, 42 decided, with an overturn rate of
**66.7%** and **$143,400.00** recovered. Payer D has the highest denial rate, **16.0%**. Payer B
pays below contract on 15 of 105 compared claims (shortfall **$930.60**). The top worklist item
is claim C000363 with a score of **$6,240.00**.

## Sample output

`denial-lab report examples/demo` (first lines):

<!-- sample-start -->
```text
denial-lab report: Synthetic Community Hospital (fictional)
As of 2026-12-01. Dollars are charges and payments in USD. Synthetic data only. Flags are for review. Code tables are illustrative and partial; the official CARC and RARC lists are maintained by X12 and WPC. Recoverability weights are planning assumptions, not measured values.

Summary
  Files read / claims used          35 / 1,096 (574 from 835, 522 from CSV; 4 dropped as duplicates or unreadable; 2 left out as reversals (CLP02 = 22) or the claims they reverse)
  Billed / paid                     $4,200,700.00 / $1,761,158.10
  Initial denials                   121 claims (11.0%), $337,841.00 (8.0% of billed)
  Final denials (after appeals)     97 claims (8.9%), $194,441.00
  Appeals                           77 filed (63.6% of denials), 42 decided, overturn rate 66.7%, $143,400.00 recovered (86.2% of decided denial $)
  Preventable denial $              $247,273.00 of $337,841.00 (73.2%)
  Days to payment                   median 30.0, mean 30.4, p90 42.0 (n=1,059)
  Open denials to rework            68 claims, $92,187.00
  PLB adjustments                   4 ($323.40 as written; provider-level, review)
  Flags                             49 (22 error, 27 warning)

Denials by payer
  Payer      Claims  Denied   Rate     Denied $  $ rate     Final $  Recovered $
  Payer E       203      23  11.3%  $120,433.00   13.1%  $85,342.00   $35,091.00
  Payer F       128      19  14.8%   $70,560.00   12.6%  $31,590.00   $38,970.00
  Payer C       184      13   7.1%   $55,055.00    7.1%   $6,922.00   $48,133.00
  Payer D       162      26  16.0%   $43,240.00   10.3%  $32,431.00   $10,809.00
  Payer B       194      25  12.9%   $29,078.00    4.0%  $21,954.00    $7,124.00
  Payer A       221      15   6.8%   $19,475.00    2.5%  $16,202.00    $3,273.00
  (missing)       4       0   0.0%        $0.00    0.0%       $0.00        $0.00
```
<!-- sample-end -->

## Development

```sh
python -m pip install -e ".[dev]"
ruff check .
python -m pytest
```

The demo is deterministic (`random.Random(20261205)`); a test regenerates it and compares every
file byte for byte with `examples/` and `docs/example-report.html`. The generator simulates
claims for six payers (three send 835 files with different separators, three send the CSV, one
with bare codes), then damages a known number of records on purpose so every flag rule has
something to find. The rest of the data is clean, so the flags a run reports equal the plan.
The generator also plants a payment pattern that is not a flag (two payers pay under contract
on a few codes) so the underpayment table has something to show.

## Honest limits

- **Synthetic data only.** Every claim, payer and number here is invented. The generator plants
  known patterns (one payer denies for authorization more, one pays under contract), so the
  demo results show that the pipeline can find them, not anything about real payers.
- **Modeled on the 835, not a validator.** The reader follows the public structure but skips
  most segments and does not check situational rules, code sets or balancing at the BPR level.
- **Illustrative code tables.** CARC and RARC descriptions are a short, paraphrased subset. The
  official lists belong to X12 and WPC and change over time.
- **Mappings are assumptions.** Categories, preventable settings and recoverability weights are
  defaults you are expected to change; they are not published standards or measured rates.
- **Not a billing or compliance tool.** Flags are prompts for review. Nothing here says a claim
  should be appealed, resubmitted or written off.
- **Data you bring is your responsibility.** If you run this on real remittances, handle them
  under your organization's privacy rules; the tool does not de-identify anything.
- Not affiliated with any health system or payer.
- Not medical, legal or compliance advice.

## License

MIT. See [LICENSE](LICENSE).
