"""
Step 9 - Download everything the backtest needs from LSEG Workspace (one run, resumable).

Keep LSEG Workspace open and signed in while this runs. Needs LSEG_APP_KEY (see setup).

What it downloads (all into data/raw/lseg/):
  A. constituents.csv  - FTSE All-Share (= FTSE 350 + SmallCap) and FTSE 350 members on
                         1 Jan 2023, 2024, 2025, 2026 and today: the OFFICIAL point-in-time universe,
                         including companies that later delisted (fixes survivorship)
  B. static.csv        - name, ISIN, LEI, TRBC sector/industry, free float, for every company in A
  C. fundamentals.csv  - last 6 financial years: revenue, EBITDA, EBIT, net debt, total debt,
                         cash, equity, operating cash flow, capex (in GBP) with period-end dates
  D. prices/<RIC>.csv  - daily close price and market cap (GBP), Jan 2022 - today
  E. targets_lookup.csv - deal-dataset targets that are not in A, found by name (for checking)

Run time: roughly 30-60 minutes (mostly part D). If it stops, just run it again: finished parts
and finished companies are skipped.
"""

import os
import sys
import time
import warnings
from pathlib import Path

import pandas as pd
import lseg.data as ld

warnings.filterwarnings("ignore", category=FutureWarning)   # harmless pandas notices from the LSEG library

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "lseg"
PRICE_DIR = OUT / "prices"
PRICE_DIR.mkdir(parents=True, exist_ok=True)

SNAPSHOTS = ["2023-01-01", "2024-01-01", "2025-01-01", "2026-01-01", "2026-11-21"]
INDICES = {".FTAS": "FTSE All-Share", ".FTLC": "FTSE 350"}
PRICE_START, PRICE_END = "2022-01-01", "2026-11-21"


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def get(universe, fields, params=None, tries=3):
    """ld.get_data with retries (the desktop connection occasionally times out)."""
    for i in range(tries):
        try:
            return ld.get_data(universe=universe, fields=fields, parameters=params or {})
        except Exception as e:
            log(f"   retry {i + 1}: {str(e)[:150]}")
            time.sleep(5 * (i + 1))
    return None


def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


# ----------------------------------------------------------------------------------------
# A. Point-in-time index constituents
# ----------------------------------------------------------------------------------------
def constituents():
    path = OUT / "constituents.csv"
    if path.exists():
        log("[A] constituents.csv exists - skipping")
        return pd.read_csv(path)
    frames = []
    for idx, label in INDICES.items():
        for d in SNAPSHOTS:
            df = get(idx, ["TR.IndexConstituentRIC", "TR.IndexConstituentName"],
                     {"SDate": d.replace("-", "")})
            if df is None or df.empty:
                log(f"[A] WARNING: nothing returned for {label} at {d}")
                continue
            df.columns = ["index_ric", "ric", "name"][: len(df.columns)]
            df["index"], df["snapshot"] = label, d
            frames.append(df)
            log(f"[A] {label} at {d}: {len(df)} members")
    out = pd.concat(frames, ignore_index=True)
    out.to_csv(path, index=False)
    # sanity check: the member lists must differ between dates, otherwise SDate was ignored
    sets = out[out["index"] == "FTSE All-Share"].groupby("snapshot").ric.apply(frozenset)
    if sets.nunique() == 1:
        log("[A] WARNING: member lists are identical on every date - tell Claude")
    return out


# ----------------------------------------------------------------------------------------
# B. Static data
# ----------------------------------------------------------------------------------------
def static(rics):
    path = OUT / "static.csv"
    if path.exists():
        log("[B] static.csv exists - skipping")
        return
    fields = ["TR.CommonName", "TR.ISIN", "TR.LegalEntityIdentifier", "TR.TRBCEconomicSector",
              "TR.TRBCBusinessSector", "TR.TRBCIndustry", "TR.FreeFloatPct", "TR.ExchangeName"]
    frames = []
    for i, c in enumerate(chunks(rics, 100), 1):
        df = get(c, fields)
        if df is not None:
            frames.append(df)
        log(f"[B] batch {i}: {sum(len(f) for f in frames)} rows")
    pd.concat(frames, ignore_index=True).to_csv(path, index=False)


# ----------------------------------------------------------------------------------------
# C. Annual fundamentals (last 6 financial years, GBP)
# ----------------------------------------------------------------------------------------
def fundamentals(rics):
    path = OUT / "fundamentals.csv"
    if path.exists():
        log("[C] fundamentals.csv exists - skipping")
        return
    fields = ["TR.Revenue.periodenddate", "TR.Revenue", "TR.EBITDA", "TR.EBIT", "TR.NetDebt",
              "TR.TotalDebtOutstanding", "TR.CashAndSTInvestments", "TR.TotalEquity",
              "TR.CashFromOperatingActivities", "TR.CapitalExpenditures"]
    params = {"SDate": "0", "EDate": "-5", "Period": "FY0", "Frq": "FY", "Curn": "GBP", "Scale": "6"}
    frames = []
    for i, c in enumerate(chunks(rics, 25), 1):
        df = get(c, fields, params)
        if df is not None:
            frames.append(df)
        log(f"[C] batch {i}: {sum(len(f) for f in frames)} rows")
    pd.concat(frames, ignore_index=True).to_csv(path, index=False)


# ----------------------------------------------------------------------------------------
# D. Daily price and market cap
# ----------------------------------------------------------------------------------------
def price_file(r):
    """Windows-safe file name: replace every character Windows forbids (plus ^ and #)."""
    import re
    return PRICE_DIR / f"{re.sub(r'[<>:\"/\\|?*^#]', '_', r)}.csv"


def price_done(r):
    """Done = a file exists that actually contains prices (failed attempts are retried on a re-run)."""
    f = price_file(r)
    if not f.exists():
        return False
    try:
        return "Price Close" in pd.read_csv(f, nrows=1).columns
    except Exception:
        return False


def prices(rics):
    todo = [r for r in rics if not price_done(r)]
    log(f"[D] {len(rics) - len(todo)} companies done, {len(todo)} to download")
    params = {"SDate": PRICE_START, "EDate": PRICE_END, "Frq": "D", "Curn": "GBP"}
    for n, r in enumerate(todo, 1):
        df = get(r, ["TR.PriceClose.date", "TR.PriceClose", "TR.CompanyMarketCap"], params, tries=2)
        if df is None:                                   # market cap not available -> price only
            df = get(r, ["TR.PriceClose.date", "TR.PriceClose"], params, tries=2)
        (df if df is not None else pd.DataFrame({"Instrument": [r]})).to_csv(price_file(r), index=False)
        if n % 25 == 0 or n == len(todo):
            log(f"[D] {n}/{len(todo)}")


# ----------------------------------------------------------------------------------------
# E. Deal targets not found in the index lists (e.g. Main Market companies outside the All-Share)
# ----------------------------------------------------------------------------------------
def targets_lookup(known_names):
    path = OUT / "targets_lookup.csv"
    if path.exists():
        log("[E] targets_lookup.csv exists - skipping")
        return []
    deals = pd.read_csv(ROOT / "data" / "uk_main_market_bids_2023_2026.csv")
    rows, extra = [], []
    for t in sorted(deals.target.unique()):
        try:
            res = ld.discovery.search(query=t, top=3,
                                      select="DocumentTitle,RIC,IssueISIN,ExchangeName")
        except Exception as e:
            res = pd.DataFrame({"error": [str(e)[:120]]})
        res = res.assign(target=t) if res is not None else pd.DataFrame({"target": [t]})
        rows.append(res)
        time.sleep(0.3)
    out = pd.concat(rows, ignore_index=True)
    out.to_csv(path, index=False)
    log(f"[E] searched {deals.target.nunique()} targets")
    return out


if __name__ == "__main__":
    key = os.environ.get("LSEG_APP_KEY")
    if not key:
        sys.exit("LSEG_APP_KEY is not set.")
    ld.open_session(app_key=key)
    try:
        cons = constituents()
        # A few members come back with a blank RIC (seen for BioPharma Credit, AEP Plantations,
        # IG Group, Capital Gearing Trust): fill those from a hand-checked list, drop any other blanks
        manual = {"BIOPHARMA CREDIT PLC": "BPCR.L", "AEP Plantations Plc": "AEP.L",
                  "IG Group Holdings": "IGG.L", "Capital Gearing Trust": "CGT.L"}
        cons["ric"] = cons.ric.fillna("").astype(str).str.strip()
        blank = cons.ric == ""
        cons.loc[blank, "ric"] = cons.loc[blank, "name"].map(manual).fillna("")
        cons.to_csv(OUT / "constituents.csv", index=False)
        rics = sorted(set(cons.ric) - {""})
        log(f"{len(rics)} distinct companies across all snapshots")
        static(rics)
        fundamentals(rics)
        tl = targets_lookup(set(cons.name))
        # add target RICs found by search that are not index members (best hit per target)
        if isinstance(tl, pd.DataFrame) and "RIC" in tl.columns:
            extra = tl.dropna(subset=["RIC"]).groupby("target").RIC.first().tolist()
            # keep company codes only: '0#...' are lists (chains) and '.xxx' are indices
            extra = [r for r in extra if r not in set(rics) and not str(r).startswith(("0#", "."))]
            log(f"[E] {len(extra)} extra target RICs added to the price download")
            pd.Series(extra, name="ric").to_csv(OUT / "extra_target_rics.csv", index=False)
        extra_path = OUT / "extra_target_rics.csv"
        extra = pd.read_csv(extra_path).ric.tolist() if extra_path.exists() else []
        extra = [r for r in extra if not str(r).startswith(("0#", "."))]
        prices(sorted(set(rics) | set(extra)))
        log("DONE. Leave Workspace open and tell Claude it has finished.")
    finally:
        ld.close_session()
