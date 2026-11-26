# UK Take-Private Screener

**Do the "textbook" signs of a take-private target actually predict which London-listed companies get bid for, and what would a buyer pay for a realistic candidate today?**

This project:

1. builds a hand-checked dataset of every firm takeover offer for a London Main Market company, Q1 2023 – Q3 2026;
2. tests a pre-specified six-trait take-private screen on the **FTSE All-Share as it stood on each 1 January** (official LSEG point-in-time data, including companies that have since delisted);
3. reports the result honestly against simple benchmarks; and
4. values a candidate a private-equity buyer could realistically finance, using trading comparables, precedent transactions, a DCF, an LBO and a football field (`outputs/GBG_valuation.xlsx`).

---

## Headline result

> **The textbook profile of a take-private target (cheap, under-levered, beaten-down) did not predict UK bids in 2023–2026. Size did.**

| Ranking rule (each 1 January, 2023–2026) | Targets in the top fifth | Expected by chance | AUC | Permutation p |
|---|---|---|---|---|
| Six-trait score (fixed **before** seeing results) | **8 of 42** | 8.4 | 0.55 | 0.16 |
| Benchmark: cheapest EV/EBITDA | 9 of 42 | 8.4 | 0.51 | 0.26 |
| Benchmark: smallest market cap | **14 of 42** | 8.4 | **0.63** | **0.01** |

*Universe: FTSE All-Share operating companies (≈255–265 a year). 42 target-years, of which 19 were PE bids.*
*AUC = the chance a randomly chosen target ranks above a randomly chosen non-target (0.5 = coin flip).*
*Permutation p = how often 5,000 random re-assignments of "who was bid for", shuffled within each year and sector, did at least as well.*

What the data says instead:

* **Smaller companies were bid for more often.** In the smallest fifth of the market each year, about 7% of companies received a firm offer, against about 4% overall. The median target was worth £0.8bn; the median non-target £1.3bn.
* **Valuation did not matter.** Targets were about as expensive as everyone else (median EV/EBITDA 7.1× vs 7.9×).
* **Bidders bought improving businesses, not broken ones.** 74% of targets had a rising operating margin in their latest accounts, against 57% of other companies. That is the opposite of the "turnaround" hypothesis.
* **Private equity bought levered SmallCaps.** Several PE targets carried high debt, e.g. Ten Entertainment at 9.1× net debt/EBITDA including leases. The screen's "low debt" trait therefore ranked them near the bottom.
* **The six-trait score added nothing once size is controlled for.** Its AUC within size bands is 0.37, 0.52 and 0.74 (the last on only 4 targets).

*Exploratory only, because this cut was chosen after seeing the results: restricted to the FTSE 350, the six-trait score placed 8 of 26 targets in its top fifth (5.2 expected), AUC 0.61, p = 0.04.*

![Backtest](outputs/fig_backtest_quintiles.png)

### What this means for the valuation stage

Because the screen does not predict bids, the company to value is **not** simply the top-ranked name. It is chosen from first principles:

1. **Shortlist:** small, a bid in its sector in the last 12 months, not currently in an offer period.
2. **Choose:** the company where an LBO paying a 30–40% premium with about 4.5× debt still earns a sponsor a 20–25% IRR (annual return).

**Testing the LBO on real deals.** The same simplified LBO was run on 18 completed UK PE take-privates (2023–26), using only data available on 1 January of the bid year and the premium actually paid. It implies a median sponsor IRR of 11.1% (interquartile range 8.8–14.9%). The model is conservative (no cost savings, no multiple expansion), so "financeable" means clearing 11.1% at the median PE premium of 41%. Of the 48 shortlisted companies, 36 do, so the final choice was made on judgement. Excluded were oil and gas producers (depleting assets), majority-controlled companies, construction contractors and airlines. **GB Group** was chosen for its recurring software revenue, low debt, 99% free float and a prior PE approach (GTCR, 2022).

---

## Valuation: GB Group plc (LSE: GBG)

Workbook: `outputs/GBG_valuation.xlsx`. Every calculation is a live formula; inputs are blue and sourced.

**Why it is cheap.** GBG cut its FY27 revenue growth guidance to 1–3% after losing volume at a few large US identity customers, and took a £126m non-cash goodwill impairment on its Americas business (H1 FY27 results, 24 Nov 2026). The rest of the group is still growing (core segments +4.5%, Location +8.9%, Identity outside the Americas +12.3%), and guidance was kept. At 139.6p it trades at 6.5× FY27E EBITDA, against 11.2× for its core peers. At today's price the DCF implies cash flows shrinking about 5.5% a year forever.

| Method | Value per share |
|---|---|
| Trading comps (EV/EBITDA FY27E, peer minimum to median) | 163p – 272p |
| Precedent take-privates (EV/FY1 EBITDA, 25th percentile to median) | 153p – 285p |
| Precedent premiums (interquartile) | 198p – 221p |
| DCF (WACC 9.8% ± 1pt, terminal growth 1.5–3.5%) | 206p – 373p |
| Trade buyer (DCF plus half of the cost synergies) | 254p – 343p |
| **LBO: what a PE buyer could pay at a 20% to 15% IRR** | **165p – 186p (18–33% premium)** |

**The LBO** (assumptions agreed with the "council" on 26 Nov 2026):
* debt 4.0× FY27E EBITDA at 10%, with tax relief on interest capped by the UK Corporate Interest Restriction;
* net debt at completion of £64m (management's ~1.0× year-end guidance);
* 234m fully diluted shares and £10m minimum cash;
* 10% of exit equity for management;
* exit at 10% below the entry multiple, so the return does not rely on the multiple rising.

At a typical ~40% premium (195p) the sponsor earns **13% (1.9× its money)**, or 7% if EBITDA grows only 3% a year.

**Conclusion.** On cautious assumptions, a private-equity buyer cannot pay a normal UK take-private premium and still earn 20%. The most it could pay is **165–186p** for a 20–15% return. A PE bid would therefore need upside this model leaves out (plc cost savings, selling the shrinking Fraud division, add-on deals), which is also why the same simple model gives only ~11% on real past UK deals. A trade buyer with cost synergies could pay considerably more (254p+). Any offer would also sit well below the 52-week high of 261p, which a board would resist.

![Football field](outputs/fig_football_field.png)

---

## Method

**Traits** (equal weights, decided before any results were seen):

| Trait | Measured as | Hypothesis |
|---|---|---|
| Valuation | EV/EBITDA ÷ sector median | Cheap companies leave room to pay a premium |
| Leverage | Net debt / EBITDA (lower = more bid-able) | Low debt means more can be borrowed to fund the deal |
| Drawdown | Price vs 52-week high | Shareholders accept a premium more readily after a fall |
| Size | log₁₀(market cap) (smaller = more bid-able) | Smaller deals are easier to finance |
| Margin trend | Change in operating margin vs prior year (falling = more bid-able) | A slipping margin invites a buyer with a plan |
| Peer bids | Another company in the same sector bid for in the prior 12 months | Bids cluster by sector |

Each trait becomes a z-score within each year (how many standard deviations from that year's average), winsorised at the 5th/95th percentiles. Each is signed so higher = more bid-able. The score is the average of the available z-scores, and at least 4 of 6 are needed. A **PE flag** marks companies under £1.5bn where debt of 4.5× EBITDA would fund at least half of the price at a 36% premium.

**Excluded:** REITs and property companies, funds and investment trusts, asset managers, banks, lenders, brokers and insurers (EBITDA does not describe them). Also excluded are companies already bid for.

### How look-ahead bias is prevented

* **Universe:** LSEG's official FTSE All-Share membership on each date, including later-delisted companies. This removes survivorship bias.
* **Accounts:** only financial years whose results would have been **published** by the snapshot: year-end + 122 days, the 4-month UK deadline under DTR 4.1.3.
* **Prices:** the last close **before** the snapshot.
* **Already-in-play targets:** companies whose offer period was already open on 1 January (Renewi, Spire Healthcare) are dropped from that year. Checked by hand: `data/offer_period_checks.csv`.
* **Live ranking:** companies currently in an offer period (Takeover Panel disclosure table) are excluded.

---

## Repository layout

```
data/
  uk_main_market_bids_2023_2026.csv   hand-built deal dataset (source and caveats per row)
  offer_period_checks.csv             when each early-year target's offer period began
  current_offer_periods.csv           companies in an offer period at 20 Nov 2026
  raw/lseg/                           LSEG downloads (licensed: not committed)
  processed/                          panel_lseg.csv, target_match_lseg.csv, coverage_audit_lseg.csv
scripts/
  09_lseg_download.py       LSEG: index members, company data, fundamentals, daily prices
  10_lseg_pack.py           packs price files into one
  11_build_panel_lseg.py    point-in-time panel, traits, target matching, coverage audit
  12_screen_backtest_lseg.py scoring, PE flag, backtest, benchmarks, current ranking, charts
  13_lseg_forecasts.py      analyst consensus forecasts for the valuation stage
  14_shortlist_lbo.py       LBO calibration on 18 past PE deals, shortlist and financeability
  15_lseg_gbg.py            GBG consensus, peers, top shareholders, history (re-run after results)
  16_valuation_excel.py     builds outputs/GBG_valuation.xlsx (comps, precedents, DCF, LBO, football field)
  17_football_field_chart.py draws outputs/fig_football_field.png from the workbook
  01-08_*.py                first version on free data (filings.xbrl.org, Yahoo); kept for reference
outputs/                    backtest_summary.csv, current_ranking.csv, scores_all_snapshots.csv, charts
docs/GUIDE.md               full explanation of every step and concept
```

**What is not in this repository.** LSEG data is licensed to UCL for academic use and may not be redistributed. The raw downloads (`data/raw/`), the company-level panel (`data/processed/`) and the company-level output tables built from them are therefore excluded. The scripts re-create all of them for anyone with LSEG access. The charts, the aggregated backtest table (`outputs/backtest_summary.csv`) and the GBG workbook, which contains a small number of sourced figures, are included.

### Reproduce (needs LSEG Workspace and an app key in `LSEG_APP_KEY`)

```bash
pip install pandas numpy matplotlib lseg-data
python scripts/09_lseg_download.py      # ~40 min
python scripts/10_lseg_pack.py
python scripts/11_build_panel_lseg.py
python scripts/12_screen_backtest_lseg.py
```

---

## Data sources

| Data | Source |
|---|---|
| Takeover offers | Ashurst UK public M&A reviews (2023 – Q2 2026); HSF Kramer monthly updates and Rule 2.7 announcements (Q3 2026) |
| Index membership, prices, market caps, fundamentals, sectors (TRBC) | LSEG Workspace (via UCL licence) |
| Offer-period dates | Takeover Panel disclosure table; company RNS announcements |

## Limitations

1. **Small sample.** 42 target-years over four years, so confidence intervals are wide. That is why the score was not refitted after seeing results.
2. **Narrowed universe.** Of 96 targets, 35 were property companies, funds or financials (excluded) and 17 were outside the All-Share (mostly AIM). The conclusions apply to operating companies in the All-Share.
3. **Partial final year.** 2026 outcomes run only to the end of Q3.
4. **Current classifications.** LSEG gives each company's *current* sector. For a few taken-over companies that is the post-deal holding company; these were corrected by hand (listed in `11_build_panel_lseg.py`).
5. **Restated figures.** LSEG may show historical accounts as later restated, a small source of look-ahead.
6. **A ranking, not a prediction.** No company on the current list will necessarily be bid for.
