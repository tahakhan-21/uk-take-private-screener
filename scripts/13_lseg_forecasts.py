"""
Step 13 - Download analyst forecasts (consensus estimates) from LSEG for the valuation stage.

Keep LSEG Workspace open and signed in. Needs LSEG_APP_KEY (as for step 9). Resumable.

Why: trading comps and the LBO use FORECAST earnings (next financial year = FY1, the one after = FY2),
which only a paid source has. We download them now, before the LSEG licence ends, for:
  A. every company that could be chosen or used as a peer: all operating companies in the
     21 Nov 2026 universe  -> data/raw/lseg/forecasts_current.csv
  B. every deal target, AS AT 1 January of its bid year (what analysts expected before the bid),
     to test our valuation method on real deals -> data/raw/lseg/forecasts_targets_asof.csv
  C. latest price, shares in issue and analysts' target price -> data/raw/lseg/market_now.csv

Output format (A, B): one row per company x item x period, so a field LSEG cannot supply is simply
missing and does not stop the rest. A log of anything that failed is printed at the end.
"""

import os
import sys
import time
import warnings
from pathlib import Path

import pandas as pd
import lseg.data as ld

warnings.filterwarnings("ignore", category=FutureWarning)
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "lseg"
PROC = ROOT / "data" / "processed"

# Consensus (mean of analysts' forecasts), in GBP millions
EST_FIELDS = {"TR.RevenueMean": "revenue", "TR.EBITDAMean": "ebitda", "TR.EBITMean": "ebit",
              "TR.EPSMean": "eps", "TR.NetDebtMean": "net_debt", "TR.CapexMean": "capex",
              "TR.EBITDANumOfEst": "n_analysts_ebitda"}
PERIODS = ["FY1", "FY2"]
failures = []


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def get(universe, fields, params=None, tries=3):
    for k in range(1, tries + 1):
        try:
            return ld.get_data(universe=universe, fields=fields, parameters=params or {})
        except Exception as e:
            log(f"   retry {k}: {str(e)[:120]}")
            time.sleep(2 * k)
    return None


def chunks(seq, n):
    seq = list(seq)
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def estimates(rics, asof=None):
    """Long table: ric, item, period, asof, value. One field at a time so a bad field can't block others."""
    rows = []
    for period in PERIODS:
        for fld, item in EST_FIELDS.items():
            params = {"Period": period, "Curn": "GBP", "Scale": "6"}
            if item in ("eps", "n_analysts_ebitda"):
                params.pop("Scale")                  # per-share / counts are not scaled
            if asof:
                params["SDate"] = asof               # consensus as it stood on that date
            for c in chunks(rics, 100):
                df = get(c, [fld], params)
                if df is None or df.shape[1] < 2:
                    failures.append(f"{fld} {period} {asof or 'now'} ({len(c)} cos)")
                    continue
                df.columns = ["ric", "value"]
                rows.append(df.assign(item=item, period=period, asof=asof or "now"))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


if __name__ == "__main__":
    key = os.environ.get("LSEG_APP_KEY")
    if not key:
        sys.exit("LSEG_APP_KEY is not set - see the setup step")
    ld.open_session(app_key=key)

    panel = pd.read_csv(PROC / "panel_lseg.csv", parse_dates=["snap"])
    cur = panel[(panel.snap == panel.snap.max()) & ~panel.is_property_or_fund & ~panel.is_bank_insurer]
    cur_rics = sorted(cur.ric.unique())
    log(f"{len(cur_rics)} current operating companies")

    # A. current consensus
    path = OUT / "forecasts_current.csv"
    if path.exists():
        log("[A] forecasts_current.csv exists - skipping")
    else:
        a = estimates(cur_rics)
        a.to_csv(path, index=False)
        log(f"[A] {len(a)} rows, {a.ric.nunique() if len(a) else 0} companies")

    # B. consensus for each target as at 1 January of its bid year
    path = OUT / "forecasts_targets_asof.csv"
    if path.exists():
        log("[B] forecasts_targets_asof.csv exists - skipping")
    else:
        tm = pd.read_csv(PROC / "target_match_lseg.csv").dropna(subset=["ric"])
        parts = []
        for yr, g in tm.groupby("offer_year"):
            log(f"[B] {len(g)} targets bid in {yr}, consensus as at {yr}-01-01")
            parts.append(estimates(sorted(g.ric.unique()), asof=f"{yr}-01-01"))
        b = pd.concat(parts, ignore_index=True)
        b.to_csv(path, index=False)
        log(f"[B] {len(b)} rows, {b.ric.nunique() if len(b) else 0} companies")

    # C. latest market data
    path = OUT / "market_now.csv"
    if path.exists():
        log("[C] market_now.csv exists - skipping")
    else:
        fields = ["TR.CommonName", "TR.PriceClose", "TR.PriceCloseDate", "TR.SharesOutstanding",
                  "TR.PriceTargetMean", "TR.CompanyMarketCap", "TR.FiscalYearEnd"]
        frames = []
        for c in chunks(cur_rics, 100):
            df = get(c, fields, {"Curn": "GBP"})
            if df is None:                                   # fall back to the essentials
                df = get(c, ["TR.CommonName", "TR.PriceClose", "TR.SharesOutstanding"], {"Curn": "GBP"})
            if df is None:
                failures.append(f"market data ({len(c)} cos)")
                continue
            frames.append(df)
        if frames:
            pd.concat(frames, ignore_index=True).to_csv(path, index=False)
        log("[C] done")

    ld.close_session()
    if failures:
        log("Some items could not be downloaded (send Claude this list):")
        for f in failures:
            print("   -", f)
    log("DONE")
