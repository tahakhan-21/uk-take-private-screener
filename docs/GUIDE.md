# Project guide: how the UK take-private screener works

This guide explains every step of the project and every finance concept it uses, in the order the work was done. It is written for someone new to the topic and should prepare you to answer interview questions about any part of the project.

*Last updated 23 November 2026. All stages are complete; GBG's figures will be refreshed after its interim results (24 Nov 2026).*

---

## 1. The question

A **take-private** happens when a buyer acquires every share of a listed company, so the company leaves the stock market. In the UK this is governed by the **Takeover Code**. Two announcements matter:

* **Rule 2.4, "possible offer"**: a bid is being discussed, or has leaked. This starts the **offer period**.
* **Rule 2.7, "firm offer"**: the bidder has committed to the terms and the funding. Our dataset counts these.

Bidders are either **strategic** (a company in the same or a related business, which can pay for **synergies**: cost savings from combining) or **financial** (a **private equity** fund or another investor, which must earn its return from the business itself, mostly through borrowing; see the LBO, section 7).

The project asks two things. Which listed companies look most like the companies that received bids? And, for the best candidate, what could a buyer afford to pay?

---

## 2. Stage 1: the deal dataset (`data/uk_main_market_bids_2023_2026.csv`)

* **Scope:** Main Market only (FTSE 100, FTSE 250, SmallCap and other Main Market companies). AIM is excluded because AIM companies are generally not required to file the structured (iXBRL) accounts the screen relies on.
* **Sources:** Ashurst's quarterly and annual UK public M&A reviews (Q1 2023 to Q2 2026), and HSF Kramer's monthly updates plus the bidders' Rule 2.7 announcements (Q3 2026).
* **Contents:** 108 firm offers for 96 targets. Where two bidders competed for one target (e.g. Spectris: Advent vs KKR), both offers are recorded, with `competing_won` / `competing_lost`.
* **Premium** = offer price ÷ share price before the bid − 1. Sources measure this against different reference prices (the day before the firm offer, or the "undisturbed" price before any leak). For Hargreaves Lansdown, for example, the premium is 22% on one basis and about 54% on the other. Each row's `value_note` says which basis was used.
* **Checks done:** the 2024 deals were compared month by month with HSF Kramer's complete lists of firm offers. Every Main Market 2024 offer found there is already in the dataset; the others were AIM companies (e.g. Keywords Studios, N Brown, Loungers). The extra 2024 deals in a law-firm count of 30 are most likely down to different definitions.

---

## 3. The data pipeline

### Final version: LSEG Workspace (scripts 09–13)

The free-data version (below) could not price most takeover targets, because Yahoo deletes delisted companies (section 9). A one-week LSEG Workspace licence through UCL fixed this. LSEG keeps delisted companies under codes such as `DPH.L^A24` (Dechra, delisted January 2024).

| Script | What it does |
|---|---|
| `09_lseg_download.py` | (A) Official FTSE All-Share and FTSE 350 members on each snapshot date (≈585 → 525 companies). (B) Name, ISIN, LEI and TRBC sector for 662 companies. (C) Six years of annual fundamentals in GBP. (D) Daily price and market cap, Jan 2022 – Nov 2026. (E) Name search for deal targets outside the index lists. |
| `10_lseg_pack.py` | Combines 671 price files into one |
| `11_build_panel_lseg.py` | Point-in-time panel, traits, target matching by LEI (79 of 96 targets), coverage audit |
| `12_screen_backtest_lseg.py` | Scores, PE flag, backtest with benchmarks and permutation test, current ranking, charts |
| `13_lseg_forecasts.py` | Analysts' consensus forecasts for the valuation stage |

Problems met: list codes (e.g. `0#...`, all of a company's bonds) and index codes cannot be priced, so they are skipped. Windows forbids `*` in file names and reserves names such as `PRN`, so file names are sanitised. LSEG shows each company's **current** sector; for a few taken-over companies that is the buyer's holding company. Those cases are corrected by hand, and the list is in script 11.

### First version: free data (scripts 01–08, kept for reference)

Each script saves its progress and can be re-run safely.

| Script | What it does | Problems met, and the fix |
|---|---|---|
| `01_universe.py` | (A) FTSE 100/250 lists as Wikipedia showed them on 1 Jan 2023–2026 and today. (B) Index of all 2,982 GB filings on filings.xbrl.org (806 companies). (C) Company → share codes (GLEIF) → London ticker (OpenFIGI) | Banks list tens of thousands of bond codes, which stalled the GLEIF step, so lookups are capped at 5 pages per company. Ordinary shares are always near the top of the list. |
| `02_financials.py` | Downloads each filing's xBRL-JSON and keeps the numeric IFRS facts that have no extra breakdown (2,962 filings, ~550k facts) | 20 filings have no data file. xBRL-JSON writes "end of 31 July" as `08-01T00:00`, so one day is subtracted to get the real date. |
| `03_prices.py` | Daily prices and share counts from Yahoo for 823 tickers | 189 returned nothing: mostly delisted takeover targets (survivorship; section 9) |
| `04_pack_prices.py` | Combines ~650 price files into one | — |
| `06_sectors.py` | Yahoo sector and industry for every priced ticker | Wikipedia's sector labels are inconsistent and sometimes wrong (Bytes Technology listed under Aerospace & Defence) |
| `05_build_panel.py` | Builds one row per company per snapshot, computes the traits, matches the deal targets to companies, and writes the coverage audit | Companies were matched by name because many have no ISIN on record. Matching needs a clear winner, so that "IP Group" does not grab "Alphawave IP Group". |
| `07_screen_backtest.py` | Scores, PE flag, backtest, current ranking, charts | — |

**Identifiers:**
* **LEI**: a 20-character global company ID used in regulatory filings.
* **ISIN**: the ID of one security (e.g. GB0002875804).
* **Ticker**: the exchange's short code (e.g. AEP); Yahoo writes London tickers as `AEP.L`.

---

## 4. Point-in-time data, and why it matters

A backtest is only honest if, on each test date, it uses **only information available on that date**. Using later information is **look-ahead bias**, and it makes a screen look far better than it is. Four rules enforce this:

1. **Universe:** the FTSE All-Share as it was on 1 January, from LSEG's official point-in-time member lists, not today's list. Using today's list would silently drop every company that has since been taken over.
2. **Accounts:** a filing counts only from its year-end + 4 months. UK listed companies must publish annual reports within four months (DTR 4.1.3).
3. **Prices:** the last close before the snapshot.
4. **Bids already in progress:** if a target's offer period opened before 1 January, its January price already contains the bid. Four such cases were found by checking announcements: LXi REIT, Renewi, Spire Healthcare and Bluefield Solar. Renewi and Spire are operating companies and are removed from that year's test; LXi and Bluefield are excluded anyway as a REIT and a fund (`data/offer_period_checks.csv`).

**Survivorship bias** is related: a dataset that only contains companies still alive today is missing the companies we most need. This was the free data's main problem, and the reason for using LSEG (section 9).

---

## 5. The six traits

**EV (enterprise value)** = market cap + debt + lease liabilities − cash. It is the price of the whole business, debt included, and is what a buyer actually pays for.
**EBITDA** = operating profit + depreciation + amortisation. It is a rough measure of cash profit before interest and tax, and is the standard basis for valuation and for how much a lender will lend.

| # | Trait | Formula | Direction |
|---|---|---|---|
| 1 | Relative valuation | ln(EV/EBITDA ÷ sector median EV/EBITDA) | lower = more likely |
| 2 | Leverage | net debt ÷ EBITDA | lower = more likely |
| 3 | Drawdown | price ÷ 52-week high − 1 | bigger fall = more likely |
| 4 | Size | log₁₀(market cap) | smaller = more likely |
| 5 | Margin trend | operating margin this year − last year | falling = more likely |
| 6 | Peer bids | 1 if a company in the same LSEG TRBC business sector received a firm offer in the previous 12 months | 1 = more likely |

Sector-relative valuation (trait 1) matters because software companies naturally trade at higher multiples than housebuilders. "Cheap" only means something compared with peers.

**Worked example: AEP Plantations, 21 Nov 2026** (LSEG data; latest published accounts = FY2025):
* Market cap = 143p × ~379.6m shares ≈ **£543m**.
* Net debt = £0.4m debt − £188.8m cash (LSEG net debt, which also adjusts for minority interests, = **−£185m**), i.e. net cash.
* EV = 543 − 185 = **£358m**. EBITDA = **£97.5m** (operating profit £83.4m + D&A). EV/EBITDA = 358 ÷ 97.5 = **3.7×**.
* Leverage = −185 ÷ 97.5 = **−1.9×** (net cash).
* Drawdown = 143p ÷ 227p − 1 = **−37%**.
* Margin trend: operating margin 24.2%, up 3.3 percentage points on the prior year.

---

## 6. From traits to one score (z-scores)

The traits are in different units (multiples, percentages, £), so each is converted to a **z-score** within its snapshot year:

  z = (value − average across companies) ÷ standard deviation across companies

A z-score of +1 means one standard deviation above the average company. Steps:
1. **Winsorise:** cap each trait at its 5th and 95th percentile, so that one extreme value cannot dominate.
2. Compute the z-score, and flip its sign where "lower is more bid-able".
3. **Score** = the average of the six z-scores. A missing trait counts as 0 (average). A company needs at least 4 of the 6 traits.

AEP's z-scores: valuation +1.92, leverage +1.70, drawdown +1.23, size +0.59, margin −0.88 (its margin is rising), peer bid +1.09. Average = (1.92 + 1.70 + 1.23 + 0.59 − 0.88 + 1.09) ÷ 6 = **+0.94**, 6th of 239 companies (top 3%).

**Why equal weights rather than a fitted model?** The backtest has only 42 target-years (19 PE bids). A regression with six inputs needs roughly 10–20 events per input to give stable weights, and here there would be about 7 (3 for PE). Fitted weights would mostly be noise, and they could not be defended in an interview. Equal weights, each with a one-sentence deal rationale, can be. (This was the council's unanimous view; section 10.)

---

## 7. The PE flag (a one-line LBO test)

A **leveraged buyout (LBO)** funds most of the purchase with debt that the company itself repays from its cash flow. A PE buyer needs (a) a price it can pay, and (b) enough debt capacity to make the equity cheque small enough to earn its target return, typically around 20% a year.

The flag is set when **both** of these hold:
* market cap < £1.5bn, because mid-sized deals are easier to finance; and
* 4.5 × EBITDA ≥ 50% of the **entry EV**, where entry EV = market cap × 1.36 + net debt (1.36 = paying the median 36% premium).

For AEP: entry EV = 543 × 1.36 − 185 = £553m. Debt capacity = 4.5 × 97.5 = £439m, which is 79% of entry EV, so it passes.
*4.5× leverage and the 50% threshold are working assumptions. They are reviewed in the LBO stage (council decision 4).*

---

## 8. The backtest

**Design (council decision 2, fixed before writing up).** For each January snapshot, rank the eligible companies and check where that year's targets were:

* **Top-fifth count:** how many targets were in the top 20% of the ranking. By luck, about 20% of targets would be.
* **95% confidence interval:** the Wilson method, which suits small counts.
* **AUC:** pick one target and one non-target at random; AUC is the chance the ranking puts the target higher. 0.5 = coin flip, 1.0 = perfect.
* **Permutation p-value:** reshuffle *which* companies were targets 5,000 times and count how often luck does at least as well. The shuffle is done within each year × sector block, because bids cluster in sector waves and a plain shuffle would overstate the evidence.
* **Two benchmarks:** "cheapest EV/EBITDA first" and "smallest market cap first". If six traits cannot beat one, the extra traits add nothing.
* **Headline sample:** All-Share operating companies. The FTSE 350-only result is shown as exploratory, because it was looked at after the headline result was known.

**Results, 2023–2026 pooled (42 target-years, 19 PE):**

| Rule | In top fifth | By chance | AUC | p |
|---|---|---|---|---|
| Six-trait score | 8 | 8.4 | 0.55 | 0.16 |
| Cheapest EV/EBITDA | 9 | 8.4 | 0.51 | 0.26 |
| Smallest market cap | 14 | 8.4 | 0.63 | 0.01 |
| *PE bids only:* six-trait score | 1 of 19 | 3.8 | 0.54 | 0.34 |
| *PE bids only:* smallest market cap | 8 of 19 | 3.8 | 0.64 | 0.02 |

Full table, including each year and the FTSE 350 cut: `outputs/backtest_summary.csv`.

**How to read it.**
1. **The pre-specified score did no better than luck.** Its top fifth held 8 targets where chance gives 8.4.
2. **Size alone did.** The smallest fifth of companies each year held 14 targets. Put another way, about 7% of those companies received a firm offer (14 of 207 company-years), against about 4% across all companies (42 of 1,034).
3. **The other five traits add nothing once size is allowed for.** Within the largest, middle and smallest thirds by size, the score's AUC is 0.37, 0.52 and 0.74 (the last on only 4 targets).
4. **Two traits point the wrong way.** 74% of targets had a *rising* operating margin, against 57% of other companies. Several PE targets were *highly* indebted: Ten Entertainment had net debt of 9.1× EBITDA including leases, and ranked in the bottom 1%. Bidders bought small, improving businesses, often with debt already on them, not cheap broken ones.

**Why the score was not "fixed".** Dropping or flipping traits after seeing these results, then re-testing on the same 42 events, would make the backtest look better without being better. This is overfitting, and an interviewer would see through it. The findings are reported as findings, and as hypotheses to test on future bids.

**Interview version:** "I tested whether the textbook profile (cheap, under-levered, beaten-down) predicts UK bids, using data as it stood at the time. It doesn't. Size does, and PE buyers actually bought indebted, improving businesses. So I chose my valuation target on whether a deal can be financed."

---

## 9. Coverage

**Free data (first version).** FTSE 350 operating companies: only 74–98 of about 200 a year had all core traits. Only 11 of 48 FTSE 350 targets had any price, because Yahoo deletes delisted companies. That is survivorship bias in its purest form.

**LSEG (final version).** All-Share operating companies:

| Snapshot | Companies | Priced | All 5 core traits | Operating targets that year |
|---|---|---|---|---|
| Jan 2023 | 277 | 277 | 255 | 10 |
| Jan 2024 | 266 | 266 | 258 | 11 |
| Jan 2025 | 261 | 261 | 253 | 10 |
| Jan 2026 | 260 | 260 | 250 | 13 |

Of the 96 targets: 79 were matched to an LSEG company (by LEI, plus two by hand), and 78 were in the All-Share in their bid year. The other 17 were mostly AIM or unindexed companies. About 35 of the matched targets are property companies, funds or financials and are excluded from the test.

---

## 10. Decisions taken with the "council"

Each key decision is put to five independent reviewers with different angles (critic, first principles, upside, outsider, execution). Their answers then go through anonymous peer review and a chair's verdict.

**Decision 1: screener traits and weights.** Agreed points:
* use equal-weight z-scores, not a regression;
* give REITs and trusts their own NAV-discount ranking;
* compare results with chance and with a one-trait benchmark;
* measure traits before each offer period started.

The peer review also added the peer-bid trait and year-by-year reporting.

**Decision 2: backtest design (23 Nov 2026).**
* Headline the All-Share result and lead with the null result.
* Show FTSE 350 only as exploratory.
* Add a size-only benchmark and a permutation test shuffled by year and sector.
* Do not refit the score.
* Choose the valuation target on financeability, not rank.

The council's critic suspected a data bug, because PE SmallCap targets ranked low. This was checked: it was not a bug, but the levered, improving-margin pattern described in section 8.

*Still to come:* the final target choice and the LBO assumptions.

---

## 11. The current ranking and how the target will be chosen

The top of the 21 Nov 2026 ranking (`outputs/current_ranking.csv`, `outputs/fig_current_top20.png`) is FDM Group, Taylor Maritime, Hostelworld, Speedy Hire, ME Group, AEP Plantations, GB Group, Tullow Oil, Capita and On The Beach. Companies already in an offer period (Aptitude Software, Ashtead Technology, Mobico, Vesuvius) are excluded.

Because the backtest shows the score does not predict bids, the target is chosen in two steps:
1. **Shortlist:** small companies, with a bid in their sector in the last 12 months, not in an offer period.
2. **Choose:** the company where an LBO paying a 30–40% premium with about 4.5× debt still gives the buyer a 20–25% IRR.

The method is first tested on a completed 2025/26 deal, using only data from before the announcement.

---

## 12. Choosing the company to value

**Step 1: a shortlist.** From the 21 Nov 2026 ranking, 48 companies pass four filters:
* worth £150m–£1.5bn;
* a firm offer in their sector in the last 12 months;
* not currently in an offer period;
* forecasts from at least 2 analysts.

**Step 2: could a PE buyer finance it?** A simplified 5-year LBO is run for every shortlisted company (script 14). Before trusting it, it was tested on **18 real UK PE take-privates**, using only data available on 1 January of the bid year and the premium actually paid. At the prices that really happened, the model gives a median IRR of **11.1%** (interquartile range 8.8–14.9%). The model is deliberately plain (no cost-cutting plan, no rise in the multiple), so real sponsors expected more than it shows. "Financeable" therefore means clearing 11.1% at the median PE premium of 41%. 36 of the 48 companies do.

**Step 3: judgement.** A higher IRR above the pass mark is not a reason to choose a company. The model flatters shares that have fallen a long way, because it buys them cheaply and assumes they keep that multiple. The final choice ruled out:
* oil and gas producers (depleting reserves, commodity prices);
* companies controlled by one shareholder (free float below 50%);
* construction contractors (their "cash" is largely customers' and suppliers' money);
* airlines (Wizz Air already carries heavy lease debt, and EU rules restrict who can own an airline).

**GB Group (GBG)** was chosen. It sells identity-verification, fraud-prevention and address-data software, mostly on recurring contracts. It has little debt and 99% of its shares are freely traded. US PE firm GTCR explored a bid in 2022, when GBG was worth about £1.3bn. That was its market value at the time, not an offer price. Today it is worth about £320m.

---

## 13. The valuation (`outputs/GBG_valuation.xlsx`)

The workbook has eight tabs. Every calculation is a live formula. Blue cells are inputs, each with its source or "Assumption" written beside it. Black cells are formulas, green cells link to another tab, and yellow cells are key assumptions or outputs.

### 13.1 Why GBG is cheap

In August 2026 GBG cut its FY27 revenue growth guidance from mid-single digits to 1–3%. A few large US identity customers were sending fewer checks, and the head of US sales left. The shares fell about 27% that day. It has also written down the goodwill on its US business. The rest of the group is still growing: in H1 FY27 the core segments grew 4.5% and Location 8.9%. Management's medium-term target is 7–9% growth and an operating margin above 24%.

### 13.2 Trading comparables ("Comps" tab)

* **Idea:** a company should be worth roughly what the market pays for similar companies, measured as a multiple of their profit.
* **Measure:** EV / EBITDA for next year (FY1). EV includes debt, so companies with different amounts of borrowing compare fairly.
* **Peers:**
  * identity and fraud specialists (Mitek, OneSpan);
  * UK-listed software and data companies of a similar size (Kainos, Bytes, NCC, Trustpilot, Auction Technology, Baltic Classifieds, Alfa, Mony);
  * large data groups (Experian, RELX, Equifax, TransUnion, Verisk, FICO), shown for reference only because they are 30–150 times bigger.
* **Result:** GBG trades at **6.3×** against a core-peer median of **10.6×**, a 41% discount, because its growth is below the peers'. The bar on the football field therefore runs from the lowest peer multiple to the median, not above it: **169–262p**.
* **Worked example (median):** 10.6 × £64.4m FY27E EBITDA = £681m EV. Subtract £82.5m net debt to get £599m of equity. Divide by 228.9m shares: **262p**.

### 13.3 Precedent transactions ("Precedents" tab)

* **Idea:** what buyers actually paid for similar companies, including the control premium.
* **The deals:** seven UK software, data and tech take-privates from the deal dataset, 2023–26: Kin and Carta, Network International, Spirent, Darktrace, Ascential, Gamma and Pinewood.
* **The rule:** a deal's EBITDA multiple counts only if EV / last-year EBITDA is at or below 30×. Above that, the buyer was paying for rapid growth (Darktrace, Pinewood) or for earnings reshaped by disposals (Ascential). Neither describes a slow-growing company like GBG.
* **Multiples on the remaining four deals:** 25th percentile 7.0×, median 11.7×, giving **161–292p**.
* **Premiums on all seven deals:** interquartile range 42–58%. Applied to 139.8p, that gives **199–222p**.

### 13.4 DCF ("DCF" tab)

* **Idea:** a business is worth its future cash flows, discounted back at the return investors require.
* **Cash flows:**
  * FY27–29: analysts' consensus free cash flow, with after-tax interest added back to get **unlevered** cash flow (cash before any payments to lenders or shareholders);
  * FY30–31: EBITDA growth fades from 5.5% to 4.0%, at the same cash conversion as FY29 (69% of EBITDA).
* **WACC (the discount rate) = 9.8%:**
  * risk-free rate 5.3% (UK 10-year gilt, mid-Nov 2026);
  * beta 1.10 (an assumption until the LSEG beta is downloaded);
  * equity risk premium 5%;
  * so the cost of equity is 5.3% + 1.10 × 5% = 10.8%;
  * cost of debt 7.5% before tax, 25% tax, 20% debt in the mix.
* **Terminal value:** the cash flow after FY31, growing at 2.5% a year forever: UFCF × (1 + g) / (WACC − g). It is 73% of the total, which is normal.
* **Result:** EV £708m → **273p**. Varying WACC by ±1 point and growth between 1.5% and 3.5% gives **213–379p**.
* **The market-implied view:** at 139.8p, the DCF only works if GBG's cash flows shrink by about **6.5% a year forever**. That is the core of the investment case: the market is pricing permanent decline into a business whose core is still growing.

### 13.5 LBO ("LBO" tab)

* **Idea:** a PE fund borrows much of the price, uses the company's cash to repay the debt, and sells after about five years. The question is how much it can pay and still earn its target return.
* **Assumptions** (checked by the council on 26 Nov 2026, which found two errors in the first version):
  * **Net debt at completion £64m.** The first version used analysts' £46m, but GBG reported £98.9m at H1 and management expects about 1.0× EBITDA by year end. Once an offer is made, the Takeover Code (Rule 21) stops further buybacks.
  * **Tax relief on interest capped.** The UK Corporate Interest Restriction limits deductible interest to 30% of EBITDA, so only part of the interest saves tax in the early years.
  * **Debt 4.0× FY27E EBITDA = £257m at 10%** (SONIA ~4% plus a ~6% unitranche margin). Year-1 interest cover is 2.8×.
  * **234m fully diluted shares** (options vest on a takeover), **£10m minimum cash**, **3% fees**.
  * **Exit at 10% below the entry multiple** (7.3× against 8.1× at entry), because the entry multiple includes the takeover premium.
  * **10% of exit equity for management** (a typical incentive plan).
  * **No cost savings.** They are noted as upside instead.
* **Cash conversion 69%** is unlevered free cash flow ÷ EBITDA. Management's ~90% target is a different ratio (operating cash ÷ adjusted operating profit, before tax and capex), so the two are not in conflict.
* **Result at a 40% premium (195p):** the sponsor invests £295m and gets back about 1.9×, an **IRR of 13%**. In the downside case (EBITDA +3% a year instead of consensus) it is 7%.
* **Maximum price:** the debt path does not depend on the price, so the workbook solves exactly for the price that gives each IRR: **165p at 20%, 186p at 15%**. A grid shows how this changes with leverage (3.5–5.0×) and the exit multiple.
* **Why 13% looks fine against the 11% calibration but not against a 20% target:** real UK sponsors paid prices that this simple model scores at ~11%. They were underwriting value the model leaves out: cost savings, add-on acquisitions, disposals. GBG at a normal premium scores slightly better than they did, but a sponsor would still need its own value-creation plan to reach 20%.

### 13.6 Football field and conclusion

* **Football field:** each method appears as a price range on one chart, alongside today's price (139.6p) and the 52-week high (261p).
* **PE ability-to-pay: 165p–186p** (18–33% premium), the price range at which a sponsor earns 20% to 15%.
* **The tension:**
  * A normal UK premium (~40%, about 195p) is above what a sponsor can justify on these cautious assumptions.
  * Even 186p is 29% below the 52-week high.
  * A scheme of arrangement needs 75% of the votes cast, and the top 20 holders own about 52%.
* **Conclusion:** a PE take-private only works with an operational plan (cost savings, selling Fraud) or with the board accepting a lower premium. A trade buyer with synergies (254p+) is the more natural bidder.

---

## 14. Glossary

| Term | Meaning |
|---|---|
| Firm offer (Rule 2.7) | Binding announcement of a bid's terms and funding |
| Offer period | From the first public announcement of a possible bid until the bid completes or lapses |
| Formal sale process | A company announces it is for sale; this starts an offer period |
| Premium | Offer price ÷ undisturbed share price − 1 |
| EV | Market cap + debt + leases − cash |
| EBITDA | Operating profit + depreciation + amortisation |
| Net debt / EBITDA | Years of cash profit needed to repay debt; lenders cap new LBO debt at ~4–6× |
| Z-score | Standard deviations from the average |
| AUC | Chance a random target ranks above a random non-target (0.5 = coin flip) |
| Permutation test | Re-running the test with outcomes randomly reshuffled to see how often luck matches the real result |
| Consensus (FY1, FY2) | Average of analysts' forecasts for the next and the following financial year |
| WACC | Weighted average cost of capital: the blended return lenders and shareholders require |
| Unlevered FCF | Cash the business generates before any payments to lenders or shareholders |
| Terminal value | The value of all cash flows beyond the forecast years |
| Unitranche | A single private-credit loan that replaces separate senior and junior loans |
| Scheme of arrangement | The usual UK takeover route: needs 75% of votes cast (by value) and court approval |
| Irrevocable undertaking | A shareholder's binding promise to vote for or accept a bid |
| Money multiple (MoM) | Exit equity ÷ equity invested |
| Winsorising | Capping extreme values at chosen percentiles |
| Survivorship bias | Testing only on companies that still exist today |
| Look-ahead bias | Using information that was not yet available on the test date |
| LBO | Buying a company mostly with debt that the company repays |
| IRR | The annual return rate on the buyer's equity |
