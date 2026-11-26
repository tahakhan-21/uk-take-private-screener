"""
Step 12 - Score every company, backtest the score against real bids, and rank today's companies
(LSEG version of step 7; reads data/processed/panel_lseg.csv from step 11).

Method (pre-specified by the council BEFORE the results were seen; unchanged afterwards):
  Universe   : FTSE All-Share operating companies on each 1 January snapshot (2023-2026), from
               LSEG's official point-in-time member lists. Excluded: REITs / funds / trusts,
               banks / insurers / brokers (EBITDA is not meaningful for them), companies already
               bid for, and targets whose offer period was already open at the snapshot.
  Traits     : six z-scores, signed so that HIGHER = MORE LIKELY TO BE BID:
                 1 valuation   EV/EBITDA relative to the sector median      (cheaper  -> higher)
                 2 leverage    net debt / EBITDA                            (less debt -> higher)
                 3 drawdown    share price vs its 52-week high              (bigger fall -> higher)
                 4 size        log10(market cap)                            (smaller -> higher)
                 5 margin      change in operating margin vs prior year     (falling -> higher)
                 6 peer bids   a company in the same sector was bid for in the prior 12 months
  Score      : average of the available z-scores (missing = 0); at least 4 of 6 traits needed.
  PE flag    : market cap < GBP 1.5bn AND 4.5x EBITDA of debt funds >= 50% of the entry price
               (market cap x 1.36, the median 36% premium, plus net debt).

Backtest (council verdict 23 Nov 2026):
  Headline = All-Share sample. FTSE 350 shown only as an exploratory cut (chosen after seeing results).
  Rules compared: composite score, cheapest EV/EBITDA, smallest market cap.
  Metrics: targets in the top fifth vs the number expected by chance (20%), Wilson 95% CI,
  AUC (0.5 = coin flip), and a permutation p-value that reshuffles which companies were targets
  within each snapshot x sector block (5,000 shuffles), because bids cluster in sector waves.

Outputs (outputs/): scores_all_snapshots.csv, backtest_summary.csv, current_ranking.csv,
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

D = pd.read_csv(PROC / "panel_lseg.csv", parse_dates=["snap", "fy_end"])
deals = pd.read_csv(ROOT / "data" / "uk_main_market_bids_2023_2026.csv")
match = pd.read_csv(PROC / "target_match_lseg.csv")
CURRENT = D.snap.max()

# ---------------------------------------------------------------------------------------
# Eligible universe
# ---------------------------------------------------------------------------------------
import os
UNIVERSE = os.environ.get("UNIVERSE", "ALL")          # ALL = FTSE All-Share (headline); 350 = FTSE 350 only
E = D[((D.segment == "FTSE 350") | (UNIVERSE == "ALL")) & ~D.is_property_or_fund & ~D.is_bank_insurer
      & ~D.already_targeted & D.price.notna()].copy()

# Look-ahead guard 1: targets whose offer period was ALREADY OPEN on the 1 January snapshot have a
# price that already reflects the bid, so they are removed from that snapshot (researched by hand,
# data/offer_period_checks.csv).
chk = pd.read_csv(ROOT / "data" / "offer_period_checks.csv")
open_rics = set(chk[chk.open_at_jan_snapshot].target.map(match.set_index("target").ric).dropna())
drop = E.target_this_year & E.ric.isin(open_rics)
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
sector_of = D.dropna(subset=["sector"]).groupby("ric").sector.first()
deals["ric"] = deals.target.map(match.set_index("target").ric)
deals["sector"] = deals.ric.map(sector_of)
deals["qdate"] = pd.PeriodIndex(deals.quarter.str.replace("Q", "-Q"), freq="Q").start_time


def peer_bid(row):
    if pd.isna(row.sector):
        return np.nan
    if row.snap.year == 2023:
        return np.nan                     # no 2022 deal data -> unknown, treated as neutral
    lo = row.snap - pd.DateOffset(years=1)
    d = deals[(deals.qdate >= lo) & (deals.qdate < row.snap) & (deals.sector == row.sector)]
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


def auc(score, y):
    """Probability that a random target scores higher than a random non-target (0.5 = coin flip)."""
    m = score.notna()
    score, y = score[m], y[m].astype(bool)
    n1, n0 = y.sum(), (~y).sum()
    if n1 == 0 or n0 == 0:
        return np.nan
    r = score.rank()
    return (r[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0)


def perm_p(df, col, rule, n_iter=5000, seed=0):
    """One-sided permutation p-value for the AUC: shuffle which companies were targets WITHIN each
    snapshot x sector block (bids cluster in sector waves), and count how often luck does as well."""
    rng = np.random.default_rng(seed)
    y = df[col].astype(bool)
    actual = auc(df[rule], y)
    blocks = [ix.to_numpy() for _, ix in df.groupby(["snap", "sector"], dropna=False).groups.items()]
    yv = y.to_numpy().copy()
    pos = {i: k for k, i in enumerate(df.index)}
    blocks = [np.array([pos[i] for i in b]) for b in blocks]
    hits = 0
    for _ in range(n_iter):
        ys = yv.copy()
        for b in blocks:
            ys[b] = rng.permutation(ys[b])
        hits += auc(df[rule], pd.Series(ys, index=df.index)) >= actual
    return hits / n_iter


H = E[E.snap < CURRENT].copy()
# Three ranking rules, each as a percentile within its snapshot (1.0 = most likely to be bid):
H["rule_composite"] = H.score
H["rule_cheapest"] = -H.ev_ebitda                  # benchmark 1: cheapest EV/EBITDA first
H["rule_smallest"] = -H.log_mcap                   # benchmark 2: smallest market cap first
RULES = {"Composite score (pre-specified)": "rule_composite",
         "Benchmark: cheapest EV/EBITDA": "rule_cheapest",
         "Benchmark: smallest market cap": "rule_smallest"}
rows = []
for sample, HS in [("All-Share operating cos (headline)", H),
                   ("FTSE 350 only (exploratory, chosen after seeing results)", H[H.segment == "FTSE 350"])]:
    HS = HS.copy()
    for rname, rc in RULES.items():
        pct = HS.groupby("snap")[rc].rank(pct=True).fillna(0.5)     # missing values ranked in the middle
        HS["top"] = pct > 0.8
        for label, col in [("Any bidder", "target_this_year"), ("PE bidder", "pe_target_this_year")]:
            for snap, g in list(HS.groupby("snap")) + [("Pooled", HS)]:
                t = g[g[col]]
                k, n = int(t.top.sum()), len(t)
                lo, hi = wilson(k, n)
                pooled = isinstance(snap, str)
                rows.append({"sample": sample, "rule": rname, "outcome": label,
                             "snapshot": snap if pooled else snap.date(),
                             "companies": len(g), "targets": n, "targets_in_top_fifth": k,
                             "expected_by_chance": round(0.2 * n, 1),
                             "capture_rate": k / n if n else np.nan, "ci95_low": lo, "ci95_high": hi,
                             "auc": auc(g[rc], g[col]) if n else np.nan,
                             "perm_p_value": perm_p(g, col, rc) if pooled and n else np.nan})
BT = pd.DataFrame(rows)
BT.to_csv(OUT / "backtest_summary.csv", index=False)

# Figure: share of targets by quintile, composite vs size-only (pooled, All-Share headline sample)
fig, ax = plt.subplots(figsize=(9, 5), facecolor="white")
ax.set_facecolor("white")
n_t = int(H.target_this_year.sum())
for i, (rname, rc, colr) in enumerate([("Composite score (pre-specified)", "rule_composite", "0.3"),
                                       ("Benchmark: smallest market cap", "rule_smallest", "0.75")]):
    q = np.ceil(H.groupby("snap")[rc].rank(pct=True).fillna(0.5) * 5).clip(1, 5).astype(int)
    share = q[H.target_this_year].value_counts(normalize=True).reindex(range(1, 6), fill_value=0)
    ax.bar(np.arange(1, 6) + (i - 0.5) * 0.38, share.values * 100, width=0.38, color=colr,
           edgecolor="black", label=rname)
ax.axhline(20, color="black", linestyle="--", linewidth=1, label="Chance (20% per quintile)")
ax.set_xticks(range(1, 6), ["Q1\n(least likely)", "Q2", "Q3", "Q4", "Q5\n(most likely)"])
ax.set_xlabel("Quintile of the ranking at the 1 January snapshot")
ax.set_ylabel("Share of that year's targets (%)")
ax.set_title(f"Backtest 2023-2026: where {n_t} later bid targets ranked\n"
             "(FTSE All-Share operating companies, point-in-time LSEG data)")
ax.grid(axis="y", color="black", alpha=0.2)
for spine in ax.spines.values():
    spine.set_color("black")
ax.tick_params(colors="black")
ax.set_ylim(0, 45)
ax.legend(frameon=True, edgecolor="black", loc="upper center", ncol=3, fontsize=9)
fig.tight_layout()
fig.savefig(OUT / "fig_backtest_quintiles.png", dpi=150)
plt.close(fig)

# ---------------------------------------------------------------------------------------
# Current ranking
# ---------------------------------------------------------------------------------------
C = E[E.snap == CURRENT].sort_values("score", ascending=False)
cols = ["name", "ric", "segment", "sector", "industry", "score", "rank_pct", "pe_flag", "n_traits", "mcap_gbp", "ev_ebitda",
        "val_rel", "nd_ebitda", "drawdown_52w", "op_margin_chg", "peer_bid", "fy_end"] + zc
C[cols].to_csv(OUT / "current_ranking.csv", index=False)

top = C.head(20).iloc[::-1]
fig, ax = plt.subplots(figsize=(9, 7), facecolor="white")
ax.set_facecolor("white")
ax.barh(top.name, top.score, color=np.where(top.pe_flag, "0.2", "0.65"), edgecolor="black")
from matplotlib.patches import Patch
handles = [Patch(facecolor="0.2", edgecolor="black", label="PE flag: deal financeable and < GBP 1.5bn"),
           Patch(facecolor="0.65", edgecolor="black", label="No PE flag")]
ax.set_xlabel("Take-private score (average signed z-score, unitless)")
ax.set_title(f"Top 20 FTSE All-Share operating companies by take-private score ({CURRENT.date()})")
ax.grid(axis="x", color="black", alpha=0.2)
ax.tick_params(colors="black")
ax.legend(handles=handles, loc="lower right", frameon=True, edgecolor="black")
fig.tight_layout()
fig.savefig(OUT / "fig_current_top20.png", dpi=150)
plt.close(fig)

pd.set_option("display.width", 250)
show = BT[BT.snapshot.astype(str) == "Pooled"][["sample", "rule", "outcome", "targets", "targets_in_top_fifth",
                                                "expected_by_chance", "ci95_low", "ci95_high", "auc", "perm_p_value"]]
print(show.round(2).to_string(index=False))
print()
print(C[["name", "segment", "sector", "score", "pe_flag", "n_traits", "mcap_gbp", "ev_ebitda", "nd_ebitda",
         "drawdown_52w", "peer_bid"]].head(25).round(2).to_string(index=False))
