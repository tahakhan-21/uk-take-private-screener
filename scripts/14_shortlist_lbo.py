"""
Step 14 - Test our simplified LBO on real past deals, then use it to shortlist candidates today.

The backtest (step 12) showed the six-trait score does not predict bids, so the valuation target is
chosen from first principles (council decision 2): "could a private-equity buyer finance it?"

A. Calibration on real deals. For every past operating target with analyst forecasts as at
   1 January of its bid year, run the LBO below AT THE PREMIUM ACTUALLY PAID. This gives the IRR our
   simple model implies for deals that really happened. Our model is deliberately plain (no
   synergies, no cost-cutting plan, no multiple expansion), so it is conservative. The median
   implied IRR across past PE deals becomes our "financeable" hurdle, and the median PE premium
   becomes our base-case premium.

B. Shortlist. FTSE All-Share operating companies on 21 Nov 2026 that are
     - worth GBP 150m - 1.5bn (big enough to matter, small enough to finance),
     - in a sector with a firm offer in the last 12 months,
     - not already in an offer period,
     - profitable, with FY1 and FY2 EBITDA forecasts from at least 2 analysts.
   For each, compute the IRR at the base-case premium, and the highest premium that still clears the
   calibrated hurdle.

Simplified LBO (every assumption is a named constant below, so it can be challenged):
  Entry   equity price = market cap x (1 + premium); entry EV = that + net debt; fees = 3% of EV
          entry EBITDA = the LOWER of the FY1 and FY2 consensus (a buyer will not lend or pay against
          earnings that analysts expect to fall, e.g. FirstGroup losing its UK rail contracts)
          debt = 4.5 x entry EBITDA, capped at 75% of EV; equity = EV + fees - debt
  Years 1-5 EBITDA grows at the analysts' FY1->FY2 growth, capped between -5% and +8% a year
          cash to repay debt = EBITDA x cash conversion - interest at 8.5% x (1 - 25% tax)
          cash conversion = (operating cash flow - capex) / EBITDA from the latest accounts, capped 20-80%
  Exit    base: at the ENTRY multiple paid (entry EV / entry EBITDA), the usual LBO convention
          conservative: at the UNDISTURBED multiple (pre-premium), i.e. the premium is never recovered
  IRR     = (exit equity / entry equity) ^ (1/5) - 1

Outputs: outputs/lbo_calibration_past_deals.csv, outputs/shortlist_lbo.csv, outputs/fig_shortlist_irr.png
"""

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
LSEG, OUT = ROOT / "data" / "raw" / "lseg", ROOT / "outputs"

PREMIUM, LEVERAGE, FEES, RATE, TAX = 0.35, 4.5, 0.03, 0.085, 0.25   # PREMIUM is re-set in part A
YEARS, HURDLE = 5, 0.20                                                # HURDLE is re-set in part A
MCAP_MIN, MCAP_MAX = 150e6, 1.5e9

C = pd.read_csv(OUT / "current_ranking.csv")
panel = pd.read_csv(ROOT / "data" / "processed" / "panel_lseg.csv", parse_dates=["snap"])
now = panel[panel.snap == panel.snap.max()].set_index("ric")
for col in ["net_debt", "ocf", "capex", "ebitda", "revenue"]:
    C[col] = C.ric.map(now[col])

# Analysts' forecasts (step 13), if downloaded
fc_path = LSEG / "forecasts_current.csv"
if fc_path.exists():
    fc = pd.read_csv(fc_path)
    fc["value"] = pd.to_numeric(fc.value, errors="coerce")
    wide = fc.pivot_table(index="ric", columns=["item", "period"], values="value", aggfunc="first")
    wide.columns = [f"{i}_{p}" for i, p in wide.columns]
    for col in ["ebitda_FY1", "ebitda_FY2", "revenue_FY1", "n_analysts_ebitda_FY1"]:
        C[col] = C.ric.map(wide[col]) * (1e6 if col.startswith(("ebitda", "revenue")) else 1) \
            if col in wide else np.nan
else:
    print("NOTE: forecasts_current.csv not found - using last reported EBITDA and 3% growth")
    for col in ["ebitda_FY1", "ebitda_FY2", "revenue_FY1", "n_analysts_ebitda_FY1"]:
        C[col] = np.nan

# ----------------------------------------------------------------------------------------
# 1. Shortlist
# ----------------------------------------------------------------------------------------
S = C[(C.mcap_gbp.between(MCAP_MIN, MCAP_MAX)) & (C.peer_bid == 1) & (C.ebitda > 0)].copy()
if fc_path.exists():
    S = S[(S.ebitda_FY1 > 0) & (S.ebitda_FY2 > 0) & (S.n_analysts_ebitda_FY1 >= 2)]
print(f"Shortlist: {len(S)} companies (GBP 150m-1.5bn, peer bid in last 12 months, EBITDA > 0"
      f"{', analyst coverage' if fc_path.exists() else ''})")

# ----------------------------------------------------------------------------------------
# 2. Simplified LBO
# ----------------------------------------------------------------------------------------
def lbo(r, premium=PREMIUM, exit_case="entry"):
    e0 = min(r.ebitda_FY1, r.ebitda_FY2) if r.ebitda_FY1 > 0 else r.ebitda
    g = (r.ebitda_FY2 / r.ebitda_FY1 - 1) if (r.ebitda_FY1 > 0 and r.ebitda_FY2 > 0) else 0.03
    g = float(np.clip(g, -0.05, 0.08))
    conv = (r.ocf - abs(r.capex if r.capex == r.capex else 0)) / r.ebitda if r.ocf == r.ocf else 0.5
    conv = float(np.clip(conv, 0.2, 0.8))
    entry_ev = r.mcap_gbp * (1 + premium) + r.net_debt
    exit_mult = (entry_ev if exit_case == "entry" else r.mcap_gbp + r.net_debt) / e0
    debt = min(LEVERAGE * e0, 0.75 * entry_ev)                   # lenders rarely fund > 75% of EV
    equity = entry_ev * (1 + FEES) - debt
    if equity <= 0 or exit_mult <= 0:
        return dict(irr=np.nan, growth=g, conversion=conv, exit_mult=exit_mult, entry_ev=entry_ev,
                    debt=debt, equity=equity)
    nd, e = debt, e0
    for _ in range(YEARS):
        e *= 1 + g
        nd -= e * conv - nd * RATE * (1 - TAX)                   # all spare cash repays debt
    exit_equity = exit_mult * e - nd
    irr = (exit_equity / equity) ** (1 / YEARS) - 1 if exit_equity > 0 else -1.0
    return dict(irr=irr, growth=g, conversion=conv, exit_mult=exit_mult, entry_ev=entry_ev,
                debt=debt, equity=equity, entry_ebitda=e0, exit_equity=exit_equity)


def max_premium(r, hurdle, exit_case="entry"):
    """Highest premium (0-100%) that still gives the hurdle IRR, by bisection."""
    f = lambda prem: lbo(r, prem, exit_case)["irr"] >= hurdle
    lo, hi = 0.0, 1.0
    if not f(lo):
        return np.nan
    if f(hi):
        return hi
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) else (lo, mid)
    return lo


# ----------------------------------------------------------------------------------------
# A. Calibration on real past deals (data as at 1 January of the bid year)
# ----------------------------------------------------------------------------------------
tm = pd.read_csv(ROOT / "data" / "processed" / "target_match_lseg.csv").dropna(subset=["ric"])
deals = pd.read_csv(ROOT / "data" / "uk_main_market_bids_2023_2026.csv")
fa = pd.read_csv(LSEG / "forecasts_targets_asof.csv")
fa["value"] = pd.to_numeric(fa.value, errors="coerce")
fw = fa.pivot_table(index="ric", columns=["item", "period"], values="value", aggfunc="first")
fw.columns = [f"{i}_{p}" for i, p in fw.columns]
cal = []
for t in tm.itertuples():
    r = panel[(panel.ric == t.ric) & (panel.snap == pd.Timestamp(f"{t.offer_year}-01-01"))]
    if r.empty or t.ric not in fw.index:
        continue
    r = r.iloc[0].copy()
    if r.is_property_or_fund or r.is_bank_insurer or pd.isna(r.mcap_gbp):
        continue
    r["ebitda_FY1"], r["ebitda_FY2"] = fw.loc[t.ric].get("ebitda_FY1") * 1e6, fw.loc[t.ric].get("ebitda_FY2") * 1e6
    if not (r.ebitda_FY1 > 0 and r.ebitda_FY2 > 0):
        continue
    d = deals[deals.target == t.target]
    won = d[~d.status.astype(str).str.contains("lost|lapsed|withdrawn", case=False)]
    d = (won if len(won) else d).iloc[-1]                     # the offer that completed (or the last one)
    prem = d.premium_pct / 100
    cal.append({"target": t.target, "bid_year": t.offer_year, "bidder": d.bidder, "bidder_type": d.bidder_type,
                "premium_paid": prem, "mcap_gbp_at_jan": r.mcap_gbp,
                "ev_to_fy1_ebitda_at_jan": (r.mcap_gbp + r.net_debt) / r.ebitda_FY1,
                "implied_irr_base": lbo(r, prem)["irr"],
                "implied_irr_conservative": lbo(r, prem, "undisturbed")["irr"]})
CAL = pd.DataFrame(cal).sort_values(["bidder_type", "bid_year", "target"])
CAL.to_csv(OUT / "lbo_calibration_past_deals.csv", index=False)
pe = CAL[CAL.bidder_type == "PE"]
HURDLE = float(pe.implied_irr_base.median())
PREMIUM = float(pe.premium_paid.median())
q1, q3 = pe.implied_irr_base.quantile([0.25, 0.75])
print(f"Calibration on {len(pe)} past PE deals: implied IRR median {HURDLE:.1%} (IQR {q1:.1%}-{q3:.1%}); "
      f"median premium paid {PREMIUM:.0%}")
print(CAL.round(2).to_string(index=False))
print()

# ----------------------------------------------------------------------------------------
# B. Shortlist LBOs at the calibrated premium and hurdle
# ----------------------------------------------------------------------------------------
res = S.apply(lambda r: pd.Series(lbo(r, PREMIUM)), axis=1)
S = S.join(res)
S["irr_conservative"] = S.apply(lambda r: lbo(r, PREMIUM, "undisturbed")["irr"], axis=1)
S["clears_hurdle"] = S.irr >= HURDLE
S["max_premium_at_hurdle"] = S.apply(lambda r: max_premium(r, HURDLE), axis=1)
S["max_premium_at_hurdle_conservative"] = S.apply(lambda r: max_premium(r, HURDLE, "undisturbed"), axis=1)
S["free_float"] = S.ric.map(now["free_float"])
S = S.sort_values("irr", ascending=False)
cols = ["name", "ric", "segment", "sector", "mcap_gbp", "net_debt", "ebitda", "ebitda_FY1", "ebitda_FY2",
        "n_analysts_ebitda_FY1", "ev_ebitda", "nd_ebitda", "drawdown_52w", "score", "growth", "conversion",
        "exit_mult", "entry_ev", "debt", "equity", "irr", "irr_conservative", "clears_hurdle",
        "max_premium_at_hurdle", "max_premium_at_hurdle_conservative", "free_float"]
S[cols].to_csv(OUT / "shortlist_lbo.csv", index=False)

# Chart: IRR at a 35% premium for each shortlisted company
top = S.dropna(subset=["irr"]).head(20).iloc[::-1]
fig, ax = plt.subplots(figsize=(9, 7), facecolor="white")
ax.set_facecolor("white")
ax.barh(top.name, top.irr * 100, color=np.where(top.irr >= HURDLE, "0.25", "0.7"), edgecolor="black")
ax.axvline(HURDLE * 100, color="black", linestyle="--", linewidth=1)
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
ax.legend(handles=[Patch(facecolor="0.25", edgecolor="black", label="Clears the hurdle"),
                   Patch(facecolor="0.7", edgecolor="black", label="Below the hurdle"),
                   Line2D([0], [0], color="black", linestyle="--",
                          label=f"Hurdle: median implied IRR of past PE deals ({HURDLE:.1%})")],
          loc="lower right", frameon=True, edgecolor="black")
ax.set_xlabel(f"Sponsor IRR over 5 years (%): {PREMIUM:.0%} premium, 4.5x EBITDA debt, exit at entry multiple")
ax.set_title("Shortlist: could a private-equity buyer finance it? (simplified LBO, 21 Nov 2026)")
ax.grid(axis="x", color="black", alpha=0.2)
ax.tick_params(colors="black")
fig.tight_layout()
fig.savefig(OUT / "fig_shortlist_irr.png", dpi=150)
plt.close(fig)

pd.set_option("display.width", 250)
show = S[["name", "sector", "mcap_gbp", "free_float", "nd_ebitda", "growth", "conversion", "irr",
          "irr_conservative", "max_premium_at_hurdle", "max_premium_at_hurdle_conservative"]].copy()
show["mcap_gbp"] = (show.mcap_gbp / 1e6).round(0)
print(show.round(2).to_string(index=False))
