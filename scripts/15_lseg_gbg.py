"""
Step 15 - Download everything the GB Group (GBG) valuation needs from LSEG.

Keep LSEG Workspace open and signed in. Needs LSEG_APP_KEY. Every part is saved as soon as it
downloads. Run it again after GBG's interim results (24 Nov 2026) and again later in the week:
each run saves a NEW dated copy, so we can see how the analysts' forecasts change.

  A. gbg_consensus_<date>.csv   GBG consensus FY1-FY3: revenue, EBITDA, EBIT, EPS, DPS, net debt,
                                capex, free cash flow, number of analysts, target price
  B. peers_<date>.csv           trading-comps inputs for ~25 peers: price, market cap, EV, net debt,
                                FY1/FY2 revenue and EBITDA consensus, all in GBP
  C. gbg_holders_<date>.csv     GBG's top 20 shareholders (who would vote on a scheme of arrangement)
  D. gbg_history.csv            GBG annual fundamentals back to FY2017 (once only)

If a block fails, the rest still run; the failures are listed at the end.
"""

import os
import sys
import time
import warnings
from datetime import date
from pathlib import Path

import pandas as pd
import lseg.data as ld

warnings.filterwarnings("ignore", category=FutureWarning)
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "lseg" / "gbg"
OUT.mkdir(parents=True, exist_ok=True)
TODAY = date.today().isoformat()
GBG = "GBGP.L"

# Peers. UK small/mid-cap software & data (closest in size), global identity / data / fraud
# companies (closest in business), and UK software take-private targets for reference.
PEERS = {
    # global identity, credit-data and risk analytics (large caps: shown for reference, not in the median)
    "EXPN.L": "Experian", "REL.L": "RELX", "EFX.N": "Equifax", "TRU.N": "TransUnion",
    "VRSK.OQ": "Verisk", "FICO.N": "Fair Isaac",
    # smaller identity / fraud / authentication specialists
    "MITK.OQ": "Mitek Systems", "OSPN.OQ": "OneSpan", "IDN.OQ": "Intellicheck",
    # UK-listed small / mid-cap software and data (closest in size and listing venue)
    "KNOS.L": "Kainos", "BYIT.L": "Bytes Technology", "ALFAAL.L": "Alfa Financial Software",
    "NCCG.L": "NCC Group", "TRST.L": "Trustpilot", "BCG.L": "Baltic Classifieds", "ATG.L": "Auction Technology",
    "SGE.L": "Sage", "RMV.L": "Rightmove", "MONY.L": "Mony Group", "SCTS.L": "Softcat", "FDM.L": "FDM Group",
}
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


def save(df, name):
    if df is None or df.empty:
        failures.append(name)
        return
    df.to_csv(OUT / name, index=False)
    log(f"   saved {name} ({len(df)} rows)")


def consensus_long(rics, items, periods):
    rows = []
    for period in periods:
        for fld, item in items.items():
            params = {"Period": period, "Curn": "GBP"}
            if item not in ("eps", "dps", "n_analysts"):
                params["Scale"] = "6"
            df = get(rics, [fld, f"{fld}.date"] if item != "n_analysts" else [fld], params)
            if df is None:
                df = get(rics, [fld], params)                         # without the date column
            if df is None:
                failures.append(f"{fld} {period}")
                continue
            df = df.rename(columns={df.columns[0]: "ric", df.columns[1]: "value"})
            if df.shape[1] > 2:
                df = df.rename(columns={df.columns[2]: "estimate_date"})
            rows.append(df.assign(item=item, period=period))
    return pd.concat(rows, ignore_index=True) if rows else None


if __name__ == "__main__":
    key = os.environ.get("LSEG_APP_KEY")
    if not key:
        sys.exit("LSEG_APP_KEY is not set")
    ld.open_session(app_key=key)

    # A. GBG consensus
    log("[A] GBG consensus")
    items = {"TR.RevenueMean": "revenue", "TR.EBITDAMean": "ebitda", "TR.EBITMean": "ebit",
             "TR.EPSMean": "eps", "TR.DPSMean": "dps", "TR.NetDebtMean": "net_debt",
             "TR.CapexMean": "capex", "TR.FCFMean": "fcf", "TR.EBITDANumOfEst": "n_analysts"}
    a = consensus_long([GBG], items, ["FY1", "FY2", "FY3"])
    tp = get(GBG, ["TR.PriceTargetMean", "TR.PriceTargetHigh", "TR.PriceTargetLow", "TR.RecMean",
                   "TR.PriceClose", "TR.PriceCloseDate", "TR.SharesOutstanding", "TR.Price52WeekHigh",
                   "TR.Price52WeekLow", "TR.CompanyMarketCap"], {"Curn": "GBP"})
    if a is not None and tp is not None:
        extra = tp.melt(id_vars=tp.columns[0], var_name="item", value_name="value").rename(
            columns={tp.columns[0]: "ric"}).assign(period="now")
        a = pd.concat([a, extra], ignore_index=True)
    beta = get(GBG, ["TR.WACCBeta"], tries=2)                     # separate call: an unknown field can't block the rest
    if a is not None and beta is not None and beta.shape[1] > 1:
        a = pd.concat([a, pd.DataFrame({"ric": [GBG], "item": ["Beta (LSEG WACC beta)"], "value": [beta.iloc[0, 1]],
                                        "period": ["now"]})], ignore_index=True)
    save(a, f"gbg_consensus_{TODAY}.csv")

    # B. Peers (each code is checked on its own first: one unknown code would fail a whole batch)
    log("[B] peers")
    rics = [GBG]
    for r in PEERS:
        chk = get(r, ["TR.CommonName"], tries=1)
        if chk is None or chk.iloc[:, 1].isna().all():
            failures.append(f"peer code not found: {r} ({PEERS[r]})")
        else:
            rics.append(r)
    log(f"   {len(rics) - 1} of {len(PEERS)} peer codes found")
    snap = get(rics, ["TR.CommonName", "TR.PriceClose", "TR.CompanyMarketCap", "TR.EV", "TR.NetDebt",
                      "TR.TRBCIndustry", "TR.HeadquartersCountry"], {"Curn": "GBP", "Scale": "6"})
    if snap is None:
        snap = get(rics, ["TR.CommonName", "TR.CompanyMarketCap", "TR.EV"], {"Curn": "GBP", "Scale": "6"})
    fc = consensus_long(rics, {"TR.RevenueMean": "revenue", "TR.EBITDAMean": "ebitda",
                               "TR.EBITMean": "ebit", "TR.EPSMean": "eps"}, ["FY1", "FY2"])
    if snap is not None and fc is not None:
        wide = fc.pivot_table(index="ric", columns=["item", "period"], values="value", aggfunc="first")
        wide.columns = [f"{i}_{p}" for i, p in wide.columns]
        snap = snap.rename(columns={snap.columns[0]: "ric"}).merge(wide, left_on="ric", right_index=True,
                                                                     how="left")
        snap["peer_label"] = snap.ric.map(PEERS).fillna("GB Group (target)")
    save(snap, f"peers_{TODAY}.csv")

    # C. Top shareholders
    log("[C] top shareholders")
    h = get(GBG, ["TR.InvestorFullName", "TR.SharesHeld", "TR.PctOfSharesOutHeld", "TR.InvestorType",
                  "TR.HoldingsDate"], {"StartNum": 1, "EndNum": 20})
    save(h, f"gbg_holders_{TODAY}.csv")

    # D. Long history (once)
    if not (OUT / "gbg_history.csv").exists():
        log("[D] GBG history")
        hist = get(GBG, ["TR.Revenue.periodenddate", "TR.Revenue", "TR.EBITDA", "TR.EBIT", "TR.NetIncome",
                         "TR.NetDebt", "TR.CashFromOperatingActivities", "TR.CapitalExpenditures",
                         "TR.TotalEquity", "TR.SharesOutstanding"],
                   {"SDate": "0", "EDate": "-9", "Period": "FY0", "Frq": "FY", "Curn": "GBP", "Scale": "6"})
        save(hist, "gbg_history.csv")

    ld.close_session()
    if failures:
        log("Not downloaded (send Claude this list):")
        for f in failures:
            print("   -", f)
    log("DONE")
