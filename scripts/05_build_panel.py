"""
Step 5 - Build the point-in-time screening panel and the coverage audit.

Reads only the files produced by steps 1-4 (data/raw/) plus the deal dataset (data/).
For each January snapshot (2023-2026) it builds:
  * the universe: FTSE 350 members on that date (Wikipedia) + other London-listed companies
    that were filing ESEF annual reports around that date (proxy for FTSE SmallCap / other
    Main Market names; AIM companies are generally not required to file ESEF)
  * price-based traits measured on the last trading day BEFORE the snapshot
  * accounting traits from the latest annual report that would have been PUBLISHED by the
    snapshot date (year-end + 4 months, the UK deadline under DTR 4.1.3) - no look-ahead
  * the outcome: did the company receive a firm offer during that calendar year?

Outputs (data/processed/):
  panel.csv              one row per company per snapshot, with traits and coverage flags
  target_match.csv       how each of the deal-dataset targets was matched to a company (for checking)
  coverage_audit.csv     coverage counts by snapshot, for all companies and for targets
"""

import difflib
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
RAW, OUT = ROOT / "data" / "raw", ROOT / "data" / "processed"
OUT.mkdir(parents=True, exist_ok=True)
SNAPS = pd.to_datetime(["2023-01-01", "2024-01-01", "2025-01-01", "2026-01-01", "2026-11-21"])
CURRENT = SNAPS[-1]          # "today" snapshot used for the live ranking (no outcome yet)
PUBLICATION_LAG = pd.Timedelta(days=122)          # 4 months from year-end to annual report
KEEP_TYPES = {"Common Stock", "REIT", "Closed-End Fund"}


def to_yahoo(t) -> str:
    t = re.sub(r"\[.*?\]", "", str(t))
    t = re.sub(r"^(LSE|LON)\s*:\s*", "", t.strip(), flags=re.I).strip().upper().rstrip("./")
    return re.sub(r"[./ ]+", "-", t) + ".L"


def norm_name(s) -> str:
    s = str(s).lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    stop = {"plc", "limited", "ltd", "the", "group", "holdings", "holding", "company", "co", "inc",
            "llc", "lp", "sa", "se", "nv", "ag", "public", "limited", "reit", "trust", "fund", "and"}
    return " ".join(w for w in s.split() if w not in stop)


# ----------------------------------------------------------------------------------------
# 1. Company master: LEI <-> Yahoo ticker
# ----------------------------------------------------------------------------------------
fi = pd.read_csv(RAW / "filings_index.csv", dtype=str)
fi["period_end"] = pd.to_datetime(fi.period_end)
names = fi.sort_values("period_end").groupby("lei").entity_name.last()

figi = pd.read_csv(RAW / "isin_figi.csv", dtype=str)
li = pd.read_csv(RAW / "lei_isins.csv", dtype=str)
plog = pd.read_csv(RAW / "prices_log.csv", dtype=str)
plog["rows"] = plog.rows.astype(float)
eq = figi[(figi.marketSector == "Equity") & (figi.exchCode == "LN") & figi.securityType.isin(KEEP_TYPES)]
eq = eq.merge(li, on="isin")
eq["yahoo"] = eq.ticker.map(to_yahoo)
eq = eq[~eq.yahoo.str.match(r"^0")]                 # '0xxx' = international order book lines
eq = eq.merge(plog[["ticker", "rows"]].rename(columns={"ticker": "yahoo"}), on="yahoo", how="left")
eq["rows"] = eq.rows.fillna(0)
master = (eq.sort_values("rows", ascending=False)
            .drop_duplicates("lei")[["lei", "yahoo", "securityType"]])
master["entity_name"] = master.lei.map(names)

# ----------------------------------------------------------------------------------------
# 2. Wikipedia FTSE 350 snapshots
# ----------------------------------------------------------------------------------------
w = pd.read_csv(RAW / "wiki_constituents.csv", dtype=str)
sector_cols = [c for c in w.columns if "sector" in c.lower()]
w["icb_sector"] = w[sector_cols].bfill(axis=1).iloc[:, 0]
w["yahoo"] = w.ticker_raw.map(to_yahoo)
# Sector columns are missing from some old page versions: use the company's sector from any snapshot
w["icb_sector"] = w.icb_sector.fillna(w.groupby("ticker_raw").icb_sector.transform("first"))
w["snap"] = pd.to_datetime(w.snapshot_date.replace("now", str(CURRENT.date())))
w = w.merge(master[["yahoo", "lei"]], on="yahoo", how="left")


def name_score(a: str, b: str) -> float:
    """Similarity of two normalised names: max of character similarity and word overlap."""
    ta, tb = set(a.split()), set(b.split())
    if not ta or not tb:
        return 0.0
    overlap = len(ta & tb) / min(len(ta), len(tb))
    return max(difflib.SequenceMatcher(None, a, b).ratio(), 0.95 * overlap)


filers = pd.DataFrame({"lei": names.index, "name": names.values})
filers["key"] = filers.name.map(norm_name)


def best_filer(name, threshold=0.93):
    k = norm_name(name)
    sc = filers.key.map(lambda c: name_score(k, c))
    i = sc.idxmax()
    # require a clear winner so 'IP Group' does not grab 'Alphawave IP Group'
    runner_up = sc.drop(i).max()
    if sc[i] >= threshold and (sc[i] == 1.0 or sc[i] - runner_up >= 0.05):
        return filers.lei[i], filers.name[i], round(sc[i], 2)
    return None, None, round(sc[i], 2)


wiki_names = w.drop_duplicates("company")[["company"]].copy()
wiki_names[["lei_by_name", "filer_name", "name_score"]] = wiki_names.company.apply(lambda n: pd.Series(best_filer(n)))
w = w.merge(wiki_names, on="company", how="left")
w["lei"] = w.lei.fillna(w.lei_by_name)

# ----------------------------------------------------------------------------------------
# 3. Universe per snapshot
# ----------------------------------------------------------------------------------------
rows = []
for s in SNAPS:
    ftse = w[w.snap == s]
    for r in ftse.itertuples():
        rows.append({"snap": s, "yahoo": r.yahoo, "lei": r.lei, "name": r.company,
                     "segment": r.index, "icb_sector": r.icb_sector})
    # other London-listed ESEF filers reporting within +/- 12 months of the snapshot
    near = fi[(fi.period_end >= s - pd.Timedelta(days=365)) & (fi.period_end < s + pd.Timedelta(days=365))]
    others = master[master.lei.isin(near.lei) & ~master.yahoo.isin(ftse.yahoo)]
    for r in others.itertuples():
        rows.append({"snap": s, "yahoo": r.yahoo, "lei": r.lei, "name": r.entity_name,
                     "segment": "Other ESEF filer", "icb_sector": np.nan})
U = pd.DataFrame(rows)
U["security_type"] = U.yahoo.map(master.set_index("yahoo").securityType)
# Sector / industry: Yahoo's consistent scheme if downloaded (step 6), else Wikipedia's label
ys_path = RAW / "yahoo_sectors.csv"
if ys_path.exists():
    ys = pd.read_csv(ys_path, dtype=str).set_index("ticker")
    U["sector"] = U.yahoo.map(ys.sector).fillna(U.icb_sector)
    U["industry"] = U.yahoo.map(ys.industry).fillna(U.icb_sector)
else:
    U["sector"] = U.icb_sector
    U["industry"] = U.icb_sector

# ----------------------------------------------------------------------------------------
# 4. Price-based traits (measured before the snapshot)
# ----------------------------------------------------------------------------------------
px = pd.read_csv(RAW / "prices_all.csv.gz", usecols=["ticker", "Date", "Close", "Volume"], parse_dates=["Date"])
cur = plog.set_index("ticker").currency
px["scale"] = np.where(px.ticker.map(cur).eq("GBp"), 0.01, 1.0)     # pence -> pounds
fx = px[px.ticker.isin(["GBPUSD_X", "GBPEUR_X"])].pivot(index="Date", columns="ticker", values="Close").sort_index()
px = px[px.ticker.str.endswith(".L")]
sh = pd.read_csv(RAW / "shares_all.csv.gz", parse_dates=["date"])


def fx_to_gbp(value, currency, date):
    """Convert an amount in USD/EUR to GBP at the rate on (or just before) `date`."""
    if currency in ("GBP", None) or pd.isna(value):
        return value
    col = {"USD": "GBPUSD_X", "EUR": "GBPEUR_X"}.get(currency)
    if col is None:
        return np.nan
    rate = fx[col].loc[:date].dropna()
    return value / rate.iloc[-1] if len(rate) else np.nan


price_rows = []
for tic, g in px.groupby("ticker"):
    g = g.set_index("Date").sort_index()
    sg = sh[sh.ticker == tic].set_index("date").shares_outstanding.sort_index()
    for s in SNAPS:
        before = g.loc[: s - pd.Timedelta(days=1)]
        if before.empty or (s - before.index[-1]).days > 10:
            continue                                        # no trading in the 10 days before
        ccy = cur.get(tic, "")
        p = before.Close.iloc[-1] * before.scale.iloc[-1]
        yr = before.loc[s - pd.Timedelta(days=365):]
        hi = yr.Close.max() * before.scale.iloc[-1]
        q = before.loc[s - pd.Timedelta(days=91):]
        adv = float(np.median(q.Close * q.scale * q.Volume)) if len(q) else np.nan
        shs = sg.loc[s - pd.Timedelta(days=90): s - pd.Timedelta(days=1)]
        if not len(shs):                                     # Yahoo share counts update irregularly:
            shs = sg.loc[s - pd.Timedelta(days=365): s - pd.Timedelta(days=1)].tail(5)   # fall back to last year
        shares = float(shs.median()) if len(shs) else np.nan
        ccy3 = "GBP" if ccy in ("GBp", "GBP") else ccy
        mcap = fx_to_gbp(p * shares, ccy3, s) if shares == shares else np.nan
        price_rows.append({"snap": s, "yahoo": tic, "price": p, "price_ccy": ccy3, "high_52w": hi,
                           "drawdown_52w": p / hi - 1 if hi else np.nan, "shares": shares,
                           "mcap_gbp": mcap, "adv_gbp": fx_to_gbp(adv, ccy3, s)})
P = pd.DataFrame(price_rows)

# ----------------------------------------------------------------------------------------
# 5. Accounting traits from the latest PUBLISHED annual report
# ----------------------------------------------------------------------------------------
x = pd.read_csv(RAW / "xbrl_facts_all.csv.gz", dtype={"filing_id": str},
                parse_dates=["start_date", "end_date"])
x["ccy"] = x.unit.str.replace("iso4217:", "", regex=False)
fi["filing_id"] = fi.filing_id.astype(str)


def pick(facts, concept, end, duration):
    """Value of `concept` for the period ending `end` (duration ~1 year, or an instant)."""
    f = facts[(facts.concept == concept) & ((facts.end_date - end).abs() <= pd.Timedelta(days=7))]
    if duration:
        f = f[~f.is_instant & ((f.end_date - f.start_date).dt.days.between(330, 400))]
    else:
        f = f[f.is_instant]
    if f.empty:
        return np.nan, None
    return f.value.iloc[0], f.ccy.iloc[0]


def first(facts, concepts, end, duration):
    for c in concepts:
        v, ccy = pick(facts, c, end, duration)
        if v == v:
            return v, ccy
    return np.nan, None


def summed(facts, concepts, end, duration):
    vals = [pick(facts, c, end, duration) for c in concepts]
    got = [(v, c) for v, c in vals if v == v]
    return (sum(abs(v) for v, _ in got), got[0][1]) if got else (np.nan, None)


DA_SINGLE = ["DepreciationAndAmortisationExpense", "AdjustmentsForDepreciationAndAmortisationExpense",
             "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss",
             "AdjustmentsForDepreciationAndAmortisationExpenseAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss"]


def financials(facts, end):
    d = {}
    for key, concepts, dur in [
        ("revenue", ["Revenue", "RevenueFromContractsWithCustomers", "RevenueAndOperatingIncome"], True),
        ("op_profit", ["ProfitLossFromOperatingActivities"], True),
        ("cash", ["CashAndCashEquivalents"], False),
        ("equity", ["EquityAttributableToOwnersOfParent", "Equity"], False),
        ("assets", ["Assets"], False),
        ("ocf", ["CashFlowsFromUsedInOperatingActivities"], True),
        ("inv_property", ["InvestmentProperty"], False),
        ("finance_costs", ["FinanceCosts"], True),
        ("interest_income_rev", ["RevenueFromInterest", "InterestRevenueCalculatedUsingEffectiveInterestMethod",
                                 "InsuranceRevenue"], True),
    ]:
        d[key], d[key + "_ccy"] = first(facts, concepts, end, dur)
    da, ccy = first(facts, DA_SINGLE, end, True)
    if da != da:
        da, ccy = summed(facts, ["AdjustmentsForDepreciationExpense", "AdjustmentsForAmortisationExpense"], end, True)
    if da != da:
        da, ccy = summed(facts, ["DepreciationExpense", "AmortisationExpense"], end, True)
    if da != da:
        da, ccy = summed(facts, ["DepreciationPropertyPlantAndEquipment", "DepreciationRightofuseAssets",
                                 "AmortisationIntangibleAssetsOtherThanGoodwill"], end, True)
    d["da"] = abs(da) if da == da else np.nan
    debt, _ = pick(facts, "Borrowings", end, False)
    if debt != debt:
        debt, _ = summed(facts, ["LongtermBorrowings", "ShorttermBorrowings"], end, False)
    if debt != debt:
        debt, _ = summed(facts, ["NoncurrentPortionOfNoncurrentBorrowings",
                                 "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings"], end, False)
    # No borrowings tag AND no borrowing cash flows -> treat as debt-free (flagged)
    d["debt_assumed_zero"] = False
    if debt != debt:
        flows = facts[facts.concept.isin(["ProceedsFromBorrowingsClassifiedAsFinancingActivities",
                                          "RepaymentsOfBorrowingsClassifiedAsFinancingActivities"])]
        if flows.empty or (flows.value.abs().sum() == 0):
            debt, d["debt_assumed_zero"] = 0.0, True
    d["debt"] = debt
    leases, _ = pick(facts, "LeaseLiabilities", end, False)
    if leases != leases:
        leases, _ = summed(facts, ["CurrentLeaseLiabilities", "NoncurrentLeaseLiabilities"], end, False)
    d["leases"] = leases
    capex, _ = summed(facts, ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                              "PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities"], end, True)
    d["capex"] = capex
    prior = end - pd.DateOffset(years=1)
    d["revenue_prior"], _ = first(facts, ["Revenue", "RevenueFromContractsWithCustomers", "RevenueAndOperatingIncome"], prior, True)
    d["op_profit_prior"], _ = pick(facts, "ProfitLossFromOperatingActivities", prior, True)
    return d


fin_rows = []
fi_ok = fi.merge(x[["filing_id"]].drop_duplicates(), on="filing_id")
xg = dict(tuple(x.groupby("filing_id")))
for s in SNAPS:
    avail = fi_ok[fi_ok.period_end + PUBLICATION_LAG <= s]
    latest = avail.sort_values("period_end").groupby("lei").tail(1)
    for r in latest.itertuples():
        d = financials(xg[r.filing_id], r.period_end)
        ccy = d.get("revenue_ccy") or d.get("cash_ccy") or d.get("equity_ccy") or "GBP"
        for k in ["revenue", "op_profit", "cash", "equity", "assets", "ocf", "inv_property", "finance_costs",
                  "da", "debt", "leases", "capex", "revenue_prior", "op_profit_prior", "interest_income_rev"]:
            d[k] = fx_to_gbp(d[k], ccy, r.period_end)
        d = {k: v for k, v in d.items() if not str(k).endswith("_ccy")}
        fin_rows.append({"snap": s, "lei": r.lei, "fy_end": r.period_end, "report_ccy": ccy, **d})
F = pd.DataFrame(fin_rows)

# ----------------------------------------------------------------------------------------
# 6. Assemble panel and traits
# ----------------------------------------------------------------------------------------
D = U.merge(P, on=["snap", "yahoo"], how="left").merge(F, on=["snap", "lei"], how="left")
D["ebitda"] = D.op_profit + D.da
D["net_debt"] = D.debt.fillna(0) + D.leases.fillna(0) - D.cash
D["ev"] = D.mcap_gbp + D.net_debt
D["ev_ebitda"] = np.where(D.ebitda > 0, D.ev / D.ebitda, np.nan)
D["nd_ebitda"] = np.where(D.ebitda > 0, D.net_debt / D.ebitda, np.nan)
D["op_margin"] = D.op_profit / D.revenue
D["op_margin_chg"] = D.op_margin - D.op_profit_prior / D.revenue_prior
D["fcf"] = D.ocf - D.capex.fillna(0)
D["fcf_yield"] = D.fcf / D.mcap_gbp
D["p_b"] = D.mcap_gbp / D.equity
D["log_mcap"] = np.log10(D.mcap_gbp)
sect = (D.icb_sector.fillna("") + " " + D.sector.fillna("") + " " + D.industry.fillna("")).str.lower()
D["is_property_or_fund"] = (
    D.security_type.isin(["REIT", "Closed-End Fund"])
    | sect.str.contains("real estate|investment trust|closed end|reit|asset management")
    | (D.inv_property / D.assets > 0.5)
)
D["is_bank_insurer"] = sect.str.contains("bank|insurance|life ins|credit services") | (D.interest_income_rev > 0)

# ----------------------------------------------------------------------------------------
# 7. Match deal-dataset targets to companies, and label outcomes
# ----------------------------------------------------------------------------------------
deals = pd.read_csv(ROOT / "data" / "uk_main_market_bids_2023_2026.csv")
deals["year"] = deals.quarter.str[:4].astype(int)
tgt = deals.groupby("target").agg(year=("year", "min"),
                                  pe_bid=("bidder_type", lambda s: (s == "PE").any()),
                                  any_type=("bidder_type", lambda s: "/".join(sorted(set(s))))).reset_index()
match = []
for t in tgt.itertuples():
    lei, fname, sc = best_filer(t.target)
    tick = w.loc[w.lei == lei, "yahoo"].iloc[0] if lei is not None and (w.lei == lei).any() else \
        (master.set_index("lei").yahoo.get(lei) if lei is not None else None)
    match.append({"target": t.target, "offer_year": t.year, "pe_bid": t.pe_bid, "bidder_types": t.any_type,
                  "matched_filer": fname, "lei": lei, "yahoo": tick, "score": sc})
M = pd.DataFrame(match)
M["accepted"] = M.lei.notna()
acc = M[M.accepted]
D["target_this_year"] = False
D["pe_target_this_year"] = False
for r in acc.itertuples():
    hit = (D.snap.dt.year == r.offer_year) & (D.lei == r.lei)
    D.loc[hit, "target_this_year"] = True
    D.loc[hit & r.pe_bid, "pe_target_this_year"] = True

# Remove companies already bid for in an earlier year (they are no longer independent candidates)
# (kept in the panel, flagged)
first_year = acc.groupby("lei").offer_year.min()
D["already_targeted"] = D.lei.map(first_year).lt(D.snap.dt.year).fillna(False)
D.loc[D.snap == CURRENT, "already_targeted"] = D.lei.map(first_year).le(CURRENT.year).fillna(False)
D["is_current"] = D.snap == CURRENT

D.to_csv(OUT / "panel.csv", index=False)

# ----------------------------------------------------------------------------------------
# 8. Coverage audit
# ----------------------------------------------------------------------------------------
TRAITS = ["ev_ebitda", "nd_ebitda", "drawdown_52w", "log_mcap", "op_margin_chg", "fcf_yield", "p_b"]


def coverage(df, label):
    out = []
    for s, g in df.groupby("snap"):
        row = {"group": label, "snap": s.date(), "n": len(g),
               "has_price": g.price.notna().sum(), "has_mcap": g.mcap_gbp.notna().sum(),
               "has_financials": g.fy_end.notna().sum()}
        for t in TRAITS:
            row[t] = g[t].notna().sum()
        core = ["ev_ebitda", "nd_ebitda", "drawdown_52w", "log_mcap", "op_margin_chg"]
        row["all_5_core"] = g[core].notna().all(axis=1).sum()
        out.append(row)
    return out


op = D[~D.is_property_or_fund & ~D.is_bank_insurer]
aud = pd.DataFrame(
    coverage(D[D.segment != "Other ESEF filer"], "FTSE 350 (all)")
    + coverage(op[op.segment != "Other ESEF filer"], "FTSE 350 operating companies")
    + coverage(D[(D.segment != "Other ESEF filer") & D.target_this_year], "FTSE 350 targets")
    + coverage(D, "All companies")
    + coverage(op, "Operating companies (ex property/funds, banks/insurers)")
    + coverage(D[D.is_property_or_fund], "Property companies / funds")
    + coverage(D[D.target_this_year], "Targets (bid that year)")
    + coverage(op[op.target_this_year], "Operating targets")
)
aud.to_csv(OUT / "coverage_audit.csv", index=False)

# Targets that never made it into any snapshot universe
tgt_rows = D[D.target_this_year]
M["in_ftse350_that_year"] = M.lei.isin(tgt_rows.loc[tgt_rows.segment != "Other ESEF filer", "lei"])
M["in_universe_that_year"] = M.lei.isin(tgt_rows.lei)
M.to_csv(OUT / "target_match.csv", index=False)
print(aud.to_string(index=False))
print(f"\nTargets matched to a filing company: {M.accepted.sum()} of {len(M)}; in FTSE 350 in their bid "
      f"year: {M.in_ftse350_that_year.sum()}; in wider universe: {M.in_universe_that_year.sum()}")

# ----------------------------------------------------------------------------------------
# 9. Shopping list for the LSEG week: companies in the universe with no Yahoo price
# ----------------------------------------------------------------------------------------
isin_cols = [c for c in w.columns if "isin" in c.lower()]
wi = (w.assign(isin_wiki=w[isin_cols].bfill(axis=1).iloc[:, 0]).dropna(subset=["isin_wiki"])
        .drop_duplicates("company").set_index("company").isin_wiki) if isin_cols else pd.Series(dtype=str)
gb = (li.dropna()[li.dropna()["isin"].str.match(r"^(GB00|JE00|GG00|IM00|IE00)")]
        .groupby("lei")["isin"].apply(lambda s: ";".join(sorted(s)[:3])))
miss = D[D.price.isna()].assign(year=lambda d: d.snap.dt.year)
req = (miss.groupby(["yahoo", "lei"], dropna=False)
           .agg(name=("name", "first"), segment=("segment", "first"),
                snapshots=("year", lambda s: ",".join(map(str, sorted(s)))),
                is_target=("target_this_year", "any")).reset_index())
req["isin"] = req.name.map(wi).fillna(req.lei.map(gb))
req.sort_values(["is_target", "segment", "name"], ascending=[False, True, True]).to_csv(
    OUT / "lseg_price_request.csv", index=False)
print(f"LSEG request list: {len(req)} companies without Yahoo prices ({req.is_target.sum()} are targets)")
