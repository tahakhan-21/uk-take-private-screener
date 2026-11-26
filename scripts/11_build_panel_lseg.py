"""
Step 11 - Build the point-in-time screening panel from the LSEG download (replaces step 5).

Reads data/raw/lseg/ (steps 9-10), the deal dataset, and data/processed/target_match.csv
(from step 5, used only for the targets' LEIs). For each snapshot (1 Jan 2023-2026, plus
21 Nov 2026 for today's ranking):
  * universe   : the OFFICIAL FTSE All-Share members on that date (FTSE 350 + FTSE SmallCap),
                 including companies that later delisted - so there is no survivorship bias
  * price data : last close in the 10 days BEFORE the snapshot, 52-week high, market cap (LSEG)
  * accounts   : the latest financial year whose results would have been published by the
                 snapshot (year-end + 122 days, the 4-month UK deadline under DTR 4.1.3)
  * outcome    : did the company receive a firm offer (Rule 2.7) during that calendar year?

Outputs (data/processed/):
  panel_lseg.csv          one row per company per snapshot
  target_match_lseg.csv   how each deal target was matched to an LSEG company code (RIC)
  coverage_audit_lseg.csv data coverage by snapshot
"""

import difflib
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
LSEG, PROC = ROOT / "data" / "raw" / "lseg", ROOT / "data" / "processed"
PROC.mkdir(parents=True, exist_ok=True)
SNAPS = pd.to_datetime(["2023-01-01", "2024-01-01", "2025-01-01", "2026-01-01", "2026-11-21"])
CURRENT = SNAPS[-1]
PUBLICATION_LAG = pd.Timedelta(days=122)
RIC_ALIAS = {"AEP.L": "ANEA.L"}       # AEP Plantations: LSEG keeps its data under the old code
# Hand-checked corrections (each verified against the company's own website / annual report):
TARGET_RIC = {   # deal targets the automatic LEI/name match got wrong or missed
    "Foresight Sustainable Forestry Company plc": "FSF.L^G24",   # LEI map had picked Foresight Group (manager)
    "Downing Renewables & Infrastructure Trust plc": "DORE.L^K25",
}
SECTOR_FIX = {   # LSEG shows the CURRENT classification; for some taken-over companies that is the
                 # post-deal holding shell, not the business that was listed
    "NETW.L^I24": ("Financials", "Financial Technology (Fintech) & Infrastructure", "Payment Processing"),
    "APAX.L^I25": ("Financials", "Collective Investments", "Closed End Funds"),
    "JARA.L^J26": ("Financials", "Collective Investments", "Closed End Funds"),
    # investment platform / CFD broker: balance sheets hold client money, so EBITDA and net debt
    # are not comparable with operating companies (same treatment as IG Group, a broker)
    "IHPI.L": ("Financials", "Banking & Investment Services", "Investment Banking & Brokerage Services"),
    "PLUSP.L": ("Financials", "Banking & Investment Services", "Investment Banking & Brokerage Services"),
}

# ----------------------------------------------------------------------------------------
# 1. Universe: FTSE All-Share members at each snapshot; segment = FTSE 350 or SmallCap
# ----------------------------------------------------------------------------------------
c = pd.read_csv(LSEG / "constituents.csv")
c["ric"] = c.ric.replace(RIC_ALIAS)
c["snap"] = pd.to_datetime(c.snapshot)
c = c.dropna(subset=["ric"]).drop_duplicates(["index", "snap", "ric"])
f350 = set(zip(c.loc[c["index"] == "FTSE 350", "snap"], c.loc[c["index"] == "FTSE 350", "ric"]))
U = c[c["index"] == "FTSE All-Share"][["snap", "ric"]].copy()
U["segment"] = [("FTSE 350" if (s, r) in f350 else "FTSE SmallCap") for s, r in zip(U.snap, U.ric)]

st = pd.read_csv(LSEG / "static.csv")
st.columns = ["ric", "name", "isin", "lei", "econ_sector", "sector", "industry", "free_float", "exchange"]
st["ric"] = st.ric.replace(RIC_ALIAS)
st = st.sort_values("name", na_position="last").drop_duplicates("ric").set_index("ric")
for ric, (e, b, i) in SECTOR_FIX.items():
    st.loc[ric, ["econ_sector", "sector", "industry"]] = [e, b, i]
# Display name: LSEG's current name for live companies; for delisted ones (code contains ^) LSEG
# shows the post-takeover entity (e.g. "Zurich Beazley Holdings"), so use the index-list name instead
idx_name = (c.sort_values("snap").drop_duplicates("ric", keep="last").set_index("ric").name.astype(str)
              .str.replace(r"\s+(ORD|ORDS|CLOSE FUND|SHS|SHARES|NPV|GBP|REIT ORD|\().*$", "", regex=True)
              .str.title().str.replace(r"\bPlc\b", "plc", regex=True))
st["name"] = np.where(st.index.str.contains(r"\^"), st.index.map(idx_name), st.name)
st["name"] = st.name.fillna(pd.Series(st.index.map(idx_name), index=st.index))
st = st.reset_index()
U = U.merge(st, on="ric", how="left")
U["yahoo"] = U.ric                               # kept so step 7 works unchanged (code column)

# Sector exclusions (EBITDA-based measures do not make sense for these), using LSEG's TRBC scheme
U["is_property_or_fund"] = (U.econ_sector.eq("Real Estate")
                            | U.sector.isin(["Collective Investments", "Investment Holding Companies"])
                            | U.industry.eq("Investment Management & Fund Operators"))
U["is_bank_insurer"] = (U.sector.eq("Insurance")
                        | U.industry.isin(["Banks", "Consumer Lending", "Investment Banking & Brokerage Services",
                                           "Diversified Investment Services"]))

# ----------------------------------------------------------------------------------------
# 2. Price-based traits (measured before each snapshot)
# ----------------------------------------------------------------------------------------
px = pd.read_csv(LSEG / "lseg_prices_all.csv.gz", parse_dates=["date"])
px["ric"] = px.ric.replace(RIC_ALIAS)
px = px.drop_duplicates(["ric", "date"]).sort_values(["ric", "date"])
rows = []
for ric, g in px.groupby("ric"):
    g = g.set_index("date")
    for s in SNAPS:
        before = g.loc[: s - pd.Timedelta(days=1)]
        if before.empty or (s - before.index[-1]).days > 10:
            continue
        last = before.iloc[-1]
        hi = before.loc[s - pd.Timedelta(days=365):].close_gbp.max()
        rows.append({"snap": s, "ric": ric, "price": last.close_gbp, "high_52w": hi,
                     "drawdown_52w": last.close_gbp / hi - 1 if hi else np.nan,
                     "mcap_gbp": last.mcap_gbp})
P = pd.DataFrame(rows)

# ----------------------------------------------------------------------------------------
# 3. Accounting traits from the latest PUBLISHED financial year (LSEG values are GBP millions)
# ----------------------------------------------------------------------------------------
fu = pd.read_csv(LSEG / "fundamentals.csv")
fu.columns = ["ric", "fy_end", "revenue", "ebitda", "ebit", "net_debt", "debt", "cash", "equity", "ocf", "capex"]
fu["ric"] = fu.ric.replace(RIC_ALIAS)
fu["fy_end"] = pd.to_datetime(fu.fy_end, errors="coerce")
fu = fu.dropna(subset=["fy_end"]).drop_duplicates(["ric", "fy_end"])
num = ["revenue", "ebitda", "ebit", "net_debt", "debt", "cash", "equity", "ocf", "capex"]
fu[num] = fu[num].apply(pd.to_numeric, errors="coerce") * 1e6
fu = fu.sort_values(["ric", "fy_end"])
fu["revenue_prior"] = fu.groupby("ric").revenue.shift()
fu["ebit_prior"] = fu.groupby("ric").ebit.shift()
fu["prior_gap"] = (fu.fy_end - fu.groupby("ric").fy_end.shift()).dt.days
fu.loc[~fu.prior_gap.between(300, 430), ["revenue_prior", "ebit_prior"]] = np.nan   # only a true prior year

F = []
for s in SNAPS:
    avail = fu[fu.fy_end + PUBLICATION_LAG <= s]
    F.append(avail.groupby("ric").tail(1).assign(snap=s))
F = pd.concat(F, ignore_index=True).drop(columns="prior_gap")

# ----------------------------------------------------------------------------------------
# 4. Assemble panel and traits
# ----------------------------------------------------------------------------------------
D = U.merge(P, on=["snap", "ric"], how="left").merge(F, on=["snap", "ric"], how="left")
# Net debt: LSEG's figure; if missing, debt - cash
D["net_debt"] = D.net_debt.fillna(D.debt - D.cash)
D["ev"] = D.mcap_gbp + D.net_debt
D["ev_ebitda"] = np.where(D.ebitda > 0, D.ev / D.ebitda, np.nan)
D["nd_ebitda"] = np.where(D.ebitda > 0, D.net_debt / D.ebitda, np.nan)
D["op_margin"] = D.ebit / D.revenue.where(D.revenue > 0)
D["op_margin_chg"] = D.op_margin - D.ebit_prior / D.revenue_prior.where(D.revenue_prior > 0)
D["fcf_yield"] = (D.ocf - D.capex.abs().fillna(0)) / D.mcap_gbp
D["p_b"] = D.mcap_gbp / D.equity
D["log_mcap"] = np.log10(D.mcap_gbp.where(D.mcap_gbp > 0))

# ----------------------------------------------------------------------------------------
# 5. Match deal targets to LSEG companies: (a) LEI, (b) exact-ish company name
# ----------------------------------------------------------------------------------------
def norm(s):
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower().replace("&", " and "))
    stop = {"plc", "limited", "ltd", "the", "group", "holdings", "holding", "company", "co", "and"}
    return " ".join(w for w in s.split() if w not in stop)


deals = pd.read_csv(ROOT / "data" / "uk_main_market_bids_2023_2026.csv")
deals["year"] = deals.quarter.str[:4].astype(int)
tgt = deals.groupby("target").agg(offer_year=("year", "min"),
                                  pe_bid=("bidder_type", lambda s: (s == "PE").any()),
                                  bidder_types=("bidder_type", lambda s: "/".join(sorted(set(s))))).reset_index()
old = pd.read_csv(PROC / "target_match.csv").set_index("target").lei
tgt["lei"] = tgt.target.map(old)
by_lei = st.dropna(subset=["lei"]).drop_duplicates("lei").set_index("lei").ric
tgt["ric"] = tgt.lei.map(by_lei)
tgt["method"] = np.where(tgt.ric.notna(), "LEI", None)
for t, ric in TARGET_RIC.items():
    tgt.loc[tgt.target == t, ["ric", "method"]] = [ric, "manual"]
keys = st.assign(k=st.name.map(norm))
for i, r in tgt[tgt.ric.isna()].iterrows():
    sc = keys.k.map(lambda k: difflib.SequenceMatcher(None, norm(r.target), k).ratio())
    if sc.max() >= 0.92:
        tgt.loc[i, ["ric", "method"]] = [keys.ric[sc.idxmax()], f"name ({sc.max():.2f})"]
tgt["lseg_name"] = tgt.ric.map(st.set_index("ric").name)

D["target_this_year"] = False
D["pe_target_this_year"] = False
for r in tgt.dropna(subset=["ric"]).itertuples():
    hit = (D.snap.dt.year == r.offer_year) & (D.ric == r.ric) & (D.snap != CURRENT)
    D.loc[hit, "target_this_year"] = True
    D.loc[hit & r.pe_bid, "pe_target_this_year"] = True
first_year = tgt.dropna(subset=["ric"]).groupby("ric").offer_year.min()
D["already_targeted"] = D.ric.map(first_year).lt(D.snap.dt.year).fillna(False)
D.loc[D.snap == CURRENT, "already_targeted"] = D.ric.map(first_year).le(CURRENT.year).fillna(False)
D["is_current"] = D.snap == CURRENT
D.to_csv(PROC / "panel_lseg.csv", index=False)

in_univ = D[D.target_this_year].ric
tgt["in_all_share_that_year"] = tgt.ric.isin(in_univ)
tgt.to_csv(PROC / "target_match_lseg.csv", index=False)

# ----------------------------------------------------------------------------------------
# 6. Coverage audit
# ----------------------------------------------------------------------------------------
CORE = ["ev_ebitda", "nd_ebitda", "drawdown_52w", "log_mcap", "op_margin_chg"]
op = D[~D.is_property_or_fund & ~D.is_bank_insurer]
aud = []
for label, df in [("All-Share (all)", D), ("All-Share operating companies", op),
                  ("FTSE 350 operating companies", op[op.segment == "FTSE 350"]),
                  ("Operating targets", op[op.target_this_year]), ("All targets", D[D.target_this_year])]:
    for s, g in df.groupby("snap"):
        aud.append({"group": label, "snap": s.date(), "n": len(g), "has_price": g.price.notna().sum(),
                    "has_accounts": g.fy_end.notna().sum(), **{t: g[t].notna().sum() for t in CORE},
                    "all_5_core": g[CORE].notna().all(axis=1).sum()})
aud = pd.DataFrame(aud)
aud.to_csv(PROC / "coverage_audit_lseg.csv", index=False)
pd.set_option("display.width", 200)
print(aud.to_string(index=False))
print(f"\nTargets matched to an LSEG code: {tgt.ric.notna().sum()} of {len(tgt)}; "
      f"in the All-Share in their bid year: {tgt.in_all_share_that_year.sum()}")
