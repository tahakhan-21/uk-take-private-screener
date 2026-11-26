"""
Step 7 - Score every company, backtest the score against real bids, and rank today's companies.

Method (agreed by the council; see docs/):
  Universe   : FTSE 350 on each 1 January snapshot (clean point-in-time list), operating
               companies only - property companies/funds and banks/insurers are excluded
               (EBITDA-based measures do not make sense for them) - and companies already
               bid for are removed.
  Traits     : six, each turned into a z-score (how many standard deviations from the average
               company that year), signed so that HIGHER = MORE LIKELY TO BE BID:
                 1 valuation   EV/EBITDA relative to the sector median      (cheaper  -> higher)
                 2 leverage    net debt / EBITDA                            (less debt -> higher)
                 3 drawdown    share price vs its 52-week high              (bigger fall -> higher)
                 4 size        log10(market cap)                            (smaller -> higher)
                 5 margin      change in operating margin vs prior year     (falling -> higher)
                 6 peer bids   a company in the same sector was bid for in the previous year (1/0)
  Score      : the average of the available z-scores (equal weights). A missing trait counts as
               average (z = 0). A company needs at least 4 of the 6 traits to be scored.
  PE flag    : market cap < GBP 1.5bn AND debt of 4.5x EBITDA would fund >= 50% of the price a buyer
               would pay (market cap x 1.36, i.e. the median 36% premium, plus net debt).
  Backtest   : at each snapshot, rank companies by score; count what share of that year's targets
               were in the top 20% (top quintile). Chance = 20%. Compare with a one-trait
               benchmark (cheapest EV/EBITDA first). 95% confidence interval: Wilson method.

Outputs (outputs/):
  scores_all_snapshots.csv, backtest_summary.csv, current_ranking.csv,
  fig_backtest_quintiles.png, fig_current_top20.png
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
PROC, OUT = ROOT / "data" / "processed", ROOT / "outputs"
OUT.mkdir(exist_ok=True)
PREMIUM, LEVERAGE, MAX_MCAP = 0.36, 4.5, 1.5e9

D = pd.read_csv(PROC / "panel.csv", parse_dates=["snap", "fy_end"])
deals = pd.read_csv(ROOT / "data" / "uk_main_market_bids_2023_2026.csv")
match = pd.read_csv(PROC / "target_match.csv")
CURRENT = D.snap.max()

# ---------------------------------------------------------------------------------------
# Eligible universe
# ---------------------------------------------------------------------------------------
E = D[(D.segment != "Other ESEF filer") & ~D.is_property_or_fund & ~D.is_bank_insurer
      & ~D.already_targeted & D.price.notna()].copy()

# Look-ahead guard 1: targets whose offer period was ALREADY OPEN on the 1 January snapshot have a
# price that already reflects the bid, so they are removed from that snapshot (researched by hand,
# data/offer_period_checks.csv).
chk = pd.read_csv(ROOT / "data" / "offer_period_checks.csv")
open_leis = set(chk[chk.open_at_jan_snapshot].target.map(match.set_index("target").lei).dropna())
drop = E.target_this_year & E.lei.isin(open_leis)
print(f"Removed {int(drop.sum())} target-years whose offer period was open at the snapshot")
E = E[~drop]

# Look-ahead guard 2 (current ranking only): companies already in an offer period today
# (Takeover Panel disclosure table) are not "potential" targets any more.
def _norm(s):
    import re
    s = re.sub(r"[^a-z0-9 ]", " ", str(s).lower().replace("&", " and "))
    return " ".join(w for w in s.split() if w not in {"plc", "limited", "ltd", "group", "holdings", "the", "and"})
cur_op = {_norm(n) for n in pd.read_csv(ROOT / "data" / "current_offer_periods.csv").company}
in_play = (E.snap == E.snap.max()) & E.name.map(_norm).isin(cur_op)
print("Excluded from current ranking (already in an offer period):", sorted(E.loc[in_play, "name"]))
E = E[~in_play]

# ---------------------------------------------------------------------------------------
# Trait 6: sector peer bid in the previous calendar year (or previous 12 months for "today")
# ---------------------------------------------------------------------------------------
sector_of = D.dropna(subset=["industry"]).groupby("lei").industry.first()
deals["lei"] = deals.target.map(match.set_index("target").lei)
deals["sector"] = deals.lei.map(sector_of)
deals["qdate"] = pd.PeriodIndex(deals.quarter.str.replace("Q", "-Q"), freq="Q").start_time
first_bid = deals.groupby("lei").qdate.min()


def peer_bid(row):
    if pd.isna(row.industry):
        return np.nan
    if row.snap.year == 2023:
        return np.nan                     # no 2022 deal data -> unknown, treated as neutral
    lo = row.snap - pd.DateOffset(years=1)
    d = deals[(deals.qdate >= lo) & (deals.qdate < row.snap) & (deals.sector == row.industry)]
    return float(len(d) > 0)


E["peer_bid"] = E.apply(peer_bid, axis=1)

# ---------------------------------------------------------------------------------------
# Trait construction and z-scores (within each snapshot)
# ---------------------------------------------------------------------------------------
def rel_valuation(g):
    med_all = g.ev_ebitda.median()
    sec_med = g.groupby("sector").ev_ebitda.transform(lambda s: s.median() if s.notna().sum() >= 3 else np.nan)
    ratio = (g.ev_ebitda / sec_med.fillna(med_all)).clip(lower=0.1)   # negative EV (net cash > mkt cap) = very cheap
    return np.log(ratio)


E["val_rel"] = E.groupby("snap", group_keys=False).apply(rel_valuation)
TRAITS = {  # column: sign (+1 means a high value makes a bid MORE likely)
    "val_rel": -1, "nd_ebitda": -1, "drawdown_52w": -1, "log_mcap": -1, "op_margin_chg": -1, "peer_bid": +1}


def zscores(g):
    z = pd.DataFrame(index=g.index)
    for col, sign in TRAITS.items():
        v = g[col].astype(float)
        if col != "peer_bid":
            lo, hi = v.quantile([0.05, 0.95])
            v = v.clip(lo, hi)                       # stop a few extreme values dominating
        sd = v.std()
        z["z_" + col] = sign * (v - v.mean()) / sd if sd and sd == sd else np.nan
    return z


Z = E.groupby("snap", group_keys=False).apply(zscores)
E = E.join(Z)
zc = [c for c in E.columns if c.startswith("z_")]
E["n_traits"] = E[zc].notna().sum(axis=1)
E["score"] = E[zc].fillna(0).sum(axis=1) / len(zc)
E = E[E.n_traits >= 4].copy()
E["rank_pct"] = E.groupby("snap").score.rank(pct=True, ascending=True)      # 1.0 = top
E["top_quintile"] = E.rank_pct > 0.8

# PE feasibility flag
entry_ev = E.mcap_gbp * (1 + PREMIUM) + E.net_debt
E["pe_flag"] = (E.mcap_gbp < MAX_MCAP) & (E.ebitda > 0) & (LEVERAGE * E.ebitda >= 0.5 * entry_ev)

# One-trait benchmark: cheapest EV/EBITDA first (missing values ranked in the middle)
E["bench_pct"] = E.groupby("snap").ev_ebitda.rank(pct=True, ascending=False).fillna(0.5)
E["bench_top"] = E.bench_pct > 0.8

E.to_csv(OUT / "scores_all_snapshots.csv", index=False)

# ---------------------------------------------------------------------------------------
# Backtest
# ---------------------------------------------------------------------------------------
def wilson(k, n, z=1.96):
    if n == 0:
        return np.nan, np.nan
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return centre - half, centre + half


H = E[E.snap < CURRENT]
rows = []
for label, col in [("Any bidder", "target_this_year"), ("PE bidder", "pe_target_this_year")]:
    for s, g in list(H.groupby("snap")) + [("Pooled", H)]:
        t = g[g[col]]
        k, n = int(t.top_quintile.sum()), len(t)
        kb = int(t.bench_top.sum())
        lo, hi = wilson(k, n)
        rows.append({"outcome": label, "snapshot": s if isinstance(s, str) else s.date(),
                     "companies_scored": len(g), "targets_scored": n,
                     "targets_in_top_quintile": k, "capture_rate": k / n if n else np.nan,
                     "ci95_low": lo, "ci95_high": hi, "chance": 0.2,
                     "benchmark_capture": kb / n if n else np.nan,
                     "base_rate": n / len(g) if len(g) else np.nan,
                     "top_quintile_hit_rate": k / g.top_quintile.sum() if g.top_quintile.sum() else np.nan})
BT = pd.DataFrame(rows)
BT.to_csv(OUT / "backtest_summary.csv", index=False)

# Figure: share of targets by score quintile (pooled)
H = H.assign(quintile=np.ceil(H.rank_pct * 5).clip(1, 5).astype(int))
share = H[H.target_this_year].quintile.value_counts(normalize=True).reindex(range(1, 6), fill_value=0)
n_t = int(H.target_this_year.sum())
fig, ax = plt.subplots(figsize=(8, 4.5), facecolor="white")
ax.set_facecolor("white")
ax.bar(share.index, share.values * 100, color="0.35", edgecolor="black", label=f"Targets (n = {n_t})")
ax.axhline(20, color="black", linestyle="--", linewidth=1, label="Chance (20% per quintile)")
ax.set_xticks(range(1, 6), ["Q1\n(lowest score)", "Q2", "Q3", "Q4", "Q5\n(highest score)"])
ax.set_xlabel("Take-private score quintile at the January snapshot")
ax.set_ylabel("Share of that year's targets (%)")
ax.set_title("Backtest: where later bid targets ranked (FTSE 350 operating companies, 2023-2026)")
ax.grid(axis="y", color="black", alpha=0.2)
for spine in ax.spines.values():
    spine.set_color("black")
ax.tick_params(colors="black")
ax.legend(frameon=True, edgecolor="black")
fig.tight_layout()
fig.savefig(OUT / "fig_backtest_quintiles.png", dpi=150)
plt.close(fig)

# ---------------------------------------------------------------------------------------
# Current ranking
# ---------------------------------------------------------------------------------------
C = E[E.snap == CURRENT].sort_values("score", ascending=False)
cols = ["name", "yahoo", "sector", "industry", "score", "rank_pct", "pe_flag", "n_traits", "mcap_gbp", "ev_ebitda",
        "val_rel", "nd_ebitda", "drawdown_52w", "op_margin_chg", "peer_bid", "fy_end", "debt_assumed_zero"] + zc
C[cols].to_csv(OUT / "current_ranking.csv", index=False)

top = C.head(20).iloc[::-1]
fig, ax = plt.subplots(figsize=(9, 7), facecolor="white")
ax.set_facecolor("white")
ax.barh(top.name, top.score, color=np.where(top.pe_flag, "0.2", "0.65"), edgecolor="black")
from matplotlib.patches import Patch
handles = [Patch(facecolor="0.2", edgecolor="black", label="PE flag: deal financeable and < GBP 1.5bn"),
           Patch(facecolor="0.65", edgecolor="black", label="No PE flag")]
ax.set_xlabel("Take-private score (average signed z-score, unitless)")
ax.set_title(f"Top 20 FTSE 350 operating companies by take-private score ({CURRENT.date()})")
ax.grid(axis="x", color="black", alpha=0.2)
ax.tick_params(colors="black")
ax.legend(handles=handles, loc="lower right", frameon=True, edgecolor="black")
fig.tight_layout()
fig.savefig(OUT / "fig_current_top20.png", dpi=150)
plt.close(fig)

pd.set_option("display.width", 200)
print(BT.round(3).to_string(index=False))
print()
print(C[["name", "sector", "score", "pe_flag", "n_traits", "mcap_gbp", "ev_ebitda", "nd_ebitda",
         "drawdown_52w"]].head(25).round(2).to_string(index=False))
