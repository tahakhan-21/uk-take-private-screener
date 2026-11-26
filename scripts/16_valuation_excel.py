"""
Step 16 - Build the GB Group (GBG) valuation workbook: outputs/GBG_valuation.xlsx

Sheets (every calculation is a live Excel formula; inputs are blue, links to other sheets green):
  Summary         offer range, key outputs, football field chart
  Inputs          market data, consensus forecasts, history, WACC and LBO assumptions (all sourced)
  Comps           trading comparables (EV/EBITDA, EV/Sales, P/E) and implied GBG price
  Precedents      UK software / data / tech take-privates 2023-26: multiples, premiums, implied price
  DCF             5-year unlevered DCF, WACC build, WACC x growth sensitivity
  LBO             sources & uses, debt paydown, returns, max price for a target IRR, sensitivities
  Football field  every method as a price-per-share range, with the 52-week high and today's price
  Screen          the backtest and shortlist results that led to GBG (values from scripts 12 and 14)

Inputs are read from data/raw/lseg/ (steps 9, 13, 15) and the deal dataset; values that are
assumptions say so in the "Source / note" column.
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference, ScatterChart, Series
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.worksheet.properties import PageSetupProperties

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
LSEG, OUT = ROOT / "data" / "raw" / "lseg", ROOT / "outputs"
GBGDIR = LSEG / "gbg"
CONS_FILE = sorted(GBGDIR.glob("gbg_consensus_*.csv"))[-1]          # latest dated download
PEER_FILE = sorted(GBGDIR.glob("peers_*.csv"))[-1]
DATA_DATE = CONS_FILE.stem.split("_")[-1]

# ---------------------------------------------------------------------------------------
# Styles
# ---------------------------------------------------------------------------------------
FONT = "Arial"
BLUE, GREEN, BLACK = "0000FF", "008000", "000000"
f_in = Font(name=FONT, size=10, color=BLUE)
f_link = Font(name=FONT, size=10, color=GREEN)
f_calc = Font(name=FONT, size=10, color=BLACK)
f_bold = Font(name=FONT, size=10, bold=True)
f_head = Font(name=FONT, size=10, bold=True, color="FFFFFF")
f_title = Font(name=FONT, size=14, bold=True)
f_note = Font(name=FONT, size=9, italic=True, color="595959")
fill_head = PatternFill("solid", fgColor="1F3864")
fill_key = PatternFill("solid", fgColor="FFFF00")
fill_sub = PatternFill("solid", fgColor="D9E1F2")
thin = Side(style="thin", color="808080")
top_border = Border(top=thin)
GBP = '#,##0.0;(#,##0.0);"-"'
GBP0 = '#,##0;(#,##0);"-"'
PENCE = '#,##0.0"p";(#,##0.0"p");"-"'
PCT = '0.0%;(0.0%);"-"'
MULT = '0.0"x";(0.0"x");"-"'
NUM = '#,##0.0;(#,##0.0);"-"'

wb = Workbook()


def sheet(name, widths):
    ws = wb.create_sheet(name)
    ws.sheet_view.showGridLines = False
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[L(i)].width = w
    return ws


def put(ws, ref, value, font=f_calc, fmt=None, fill=None, bold=False, align=None):
    c = ws[ref]
    if font is f_note and isinstance(value, str) and value.startswith("="):
        value = "Formula: " + value[1:].strip()            # a note, not a live formula
    c.value = value
    c.font = Font(name=FONT, size=font.size, bold=bold or font.bold, italic=font.italic, color=font.color)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    if align:
        c.alignment = Alignment(horizontal=align, vertical="center", wrap_text=True)
    return c


def header(ws, row, labels, col=1):
    for j, lab in enumerate(labels):
        c = ws.cell(row=row, column=col + j, value=lab)
        c.font, c.fill = f_head, fill_head
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 30


def title(ws, text, sub):
    put(ws, "A1", text, f_title)
    put(ws, "A2", sub, f_note)


# =======================================================================================
# Load data
# =======================================================================================
cons = pd.read_csv(CONS_FILE)
cv = lambda item, period: float(pd.to_numeric(
    cons[(cons["item"] == item) & (cons["period"] == period)]["value"]).iloc[0])
cd = lambda item, period: str(cons[(cons["item"] == item) & (cons["period"] == period)]["estimate_date"].iloc[0])
hist = pd.read_csv(GBGDIR / "gbg_history.csv")
hist.columns = ["ric", "fy_end", "revenue", "ebitda", "ebit", "net_income", "net_debt", "ocf", "capex", "equity",
                "shares"]
hist = hist.sort_values("fy_end").tail(6)

price = cv("Price Close", "now") * 100                      # pence
shares = cv("Outstanding Shares", "now") / 1e6               # millions
hi52, lo52 = cv("Price 52 Week High", "now") * 100, cv("Price 52 Week Low", "now") * 100
tp_mean, tp_hi, tp_lo = (cv(f"Price Target - {k}", "now") * 100 for k in ["Mean", "High", "Low"])
nd_reported = float(hist.net_debt.iloc[-1])
fy_last = str(hist.fy_end.iloc[-1])

# Peers
pr = pd.read_csv(PEER_FILE)
pr = pr.rename(columns={"Company Market Cap": "mcap", "Enterprise Value (Daily Time Series)": "ev",
                        "Net Debt Incl. Pref.Stock & Min.Interest": "net_debt", "Country of Headquarters": "country",
                        "Company Common Name": "name"})
GROUPS = {
    "Identity & fraud specialists": ["MITK.OQ", "OSPN.OQ"],
    "UK-listed software & data (GBP 0.2-1.2bn)": ["KNOS.L", "BYIT.L", "NCCG.L", "TRST.L", "ATG.L", "BCG.L",
                                                  "ALFAAL.L", "MONY.L"],
    "Global data & risk analytics (reference only)": ["EXPN.L", "REL.L", "EFX.N", "TRU.N", "VRSK.OQ", "FICO.N"],
}
# UK names not in the peer download come from steps 9 and 13 (same LSEG fields, same date range)
mkt = pd.read_csv(LSEG / "market_now.csv")
fc = pd.read_csv(LSEG / "forecasts_current.csv")
fc["value"] = pd.to_numeric(fc.value, errors="coerce")
fund = pd.read_csv(LSEG / "fundamentals.csv").sort_values("Period End Date")
extra = []
for r in ["ALFAAL.L", "MONY.L"]:
    if r in set(pr.ric):
        continue
    m = mkt[mkt.Instrument == r].iloc[0]
    w = fc[fc.ric == r].pivot_table(index="item", columns="period", values="value")
    nd = fund[fund.Instrument == r].iloc[-1]["Net Debt Incl. Pref.Stock & Min.Interest"]
    extra.append({"ric": r, "name": m["Company Common Name"], "mcap": m["Company Market Cap"] / 1e6,
                  "net_debt": nd, "ev": m["Company Market Cap"] / 1e6 + nd, "country": "United Kingdom",
                  "revenue_FY1": w.loc["revenue", "FY1"], "revenue_FY2": w.loc["revenue", "FY2"],
                  "ebitda_FY1": w.loc["ebitda", "FY1"], "ebitda_FY2": w.loc["ebitda", "FY2"],
                  "eps_FY1": w.loc["eps", "FY1"], "eps_FY2": w.loc["eps", "FY2"],
                  "Price Close": m["Price Close"] / 1e6})
pr = pd.concat([pr, pd.DataFrame(extra)], ignore_index=True)
pr["price_gbp"] = pr["Price Close"] * 1e6                    # LSEG returned prices scaled by 1e-6

# Precedents: UK software / data / tech-enabled take-privates in the deal dataset, with LSEG data
PRECEDENT_TARGETS = ["Kin and Carta plc", "Network International Holdings plc", "Spirent Communications plc",
                     "Darktrace plc", "Ascential plc", "Gamma Communications plc",
                     "Pinewood Technologies Group plc"]
P = pd.read_csv(ROOT / "data" / "processed" / "panel_lseg.csv", parse_dates=["snap"])
tm = pd.read_csv(ROOT / "data" / "processed" / "target_match_lseg.csv").set_index("target")
deals = pd.read_csv(ROOT / "data" / "uk_main_market_bids_2023_2026.csv")
fa = pd.read_csv(LSEG / "forecasts_targets_asof.csv")
fa["value"] = pd.to_numeric(fa.value, errors="coerce")
prec = []
for t in PRECEDENT_TARGETS:
    ric = tm.loc[t, "ric"]
    d = deals[deals.target == t]
    won = d[~d.status.astype(str).str.contains("lost|lapsed|withdrawn", case=False)]
    d = (won if len(won) else d).iloc[-1]
    yr = int(d.quarter[:4])
    r = P[(P.ric == ric) & (P.snap == pd.Timestamp(f"{yr}-01-01"))].iloc[0]
    e1 = fa[(fa.ric == ric) & (fa["item"] == "ebitda") & (fa.period == "FY1")].value
    prec.append({"target": t.replace(" plc", "").replace(" Holdings", ""), "quarter": d.quarter,
                 "bidder": d.bidder.split(";")[0].replace(" Inc.", "").replace(" LLP", "").replace(" LLC", ""),
                 "type": d.bidder_type, "offer_equity": d.offer_value_gbp_m, "net_debt": r.net_debt / 1e6,
                 "ebitda_ltm": r.ebitda / 1e6, "ebitda_fy1": float(e1.iloc[0]) if len(e1) else np.nan,
                 "revenue_ltm": r.revenue / 1e6, "premium": d.premium_pct / 100, "fy_end": str(r.fy_end)[:10]})
prec = pd.DataFrame(prec)

# =======================================================================================
# Inputs sheet
# =======================================================================================
wsI = sheet("Inputs", [46, 14, 12, 12, 12, 12, 12, 60])
title(wsI, "Inputs and assumptions",
      f"GBP millions unless stated; pence per share. Blue = input, black = formula. Market data: LSEG Workspace, {DATA_DATE}.")
NAMES = {}


def inp(row, label, value, fmt, note, key=False, font=f_in):
    put(wsI, f"A{row}", label)
    put(wsI, f"B{row}", value, font, fmt, fill_key if key else None)
    put(wsI, f"H{row}", note, f_note)
    return f"Inputs!$B${row}"


r = 4
put(wsI, f"A{r}", "Market data (GB Group plc, LSE: GBG)", f_bold)
r += 1
NAMES["price"] = inp(r, "Share price (p), undisturbed", price, PENCE, f"LSEG TR.PriceClose, {DATA_DATE}"); r += 1
NAMES["shares"] = inp(r, "Shares in issue (m)", shares, NUM, f"LSEG TR.SharesOutstanding, {DATA_DATE} (falls with buybacks)"); r += 1
put(wsI, f"A{r}", "Market capitalisation")
put(wsI, f"B{r}", f"={NAMES['price']}/100*{NAMES['shares']}", f_calc, GBP)
put(wsI, f"H{r}", "= price x shares", f_note); NAMES["mcap"] = f"Inputs!$B${r}"; r += 1
NAMES["nd"] = inp(r, "Net debt, latest reported (30 Sep 2026)", 98.9, GBP,
                  "GBG H1 FY27 results, 24 Nov 2026 (up from GBP 80.1m at 31 Mar 2026: buyback and dividend). "
                  "Leverage 1.47x; management expects ~1.0x by March 2027"); r += 1
put(wsI, f"A{r}", "Enterprise value (EV) today")
put(wsI, f"B{r}", f"={NAMES['mcap']}+{NAMES['nd']}", f_calc, GBP); NAMES["ev"] = f"Inputs!$B${r}"; r += 1
NAMES["hi52"] = inp(r, "52-week high (p)", hi52, PENCE, "LSEG TR.Price52WeekHigh"); r += 1
NAMES["lo52"] = inp(r, "52-week low (p)", lo52, PENCE, "LSEG TR.Price52WeekLow"); r += 1
NAMES["tp_lo"] = inp(r, "Analyst target price: low (p)", tp_lo, PENCE, "LSEG TR.PriceTargetLow (9 analysts)"); r += 1
NAMES["tp_mean"] = inp(r, "Analyst target price: mean (p)", tp_mean, PENCE, "LSEG TR.PriceTargetMean"); r += 1
NAMES["tp_hi"] = inp(r, "Analyst target price: high (p)", tp_hi, PENCE, "LSEG TR.PriceTargetHigh"); r += 2

# Consensus table
put(wsI, f"A{r}", "Analyst consensus (mean), financial years to 31 March", f_bold); r += 1
header(wsI, r, ["Item", "FY27E", "FY28E", "FY29E", "", "", "", "Source / note"]); r += 1
CONS = {}
for item, lab in [("revenue", "Revenue"), ("ebitda", "EBITDA (adjusted)"), ("ebit", "EBIT (adjusted)"),
                  ("fcf", "Free cash flow (after interest and tax)"), ("net_debt", "Net debt, year end"),
                  ("capex", "Capex (property, plant and equipment)"), ("eps", "EPS (p)"), ("dps", "DPS (p)")]:
    put(wsI, f"A{r}", lab)
    for j, per in enumerate(["FY1", "FY2", "FY3"]):
        v = cv(item, per) * (100 if item in ("eps", "dps") else 1)
        put(wsI, f"{L(2 + j)}{r}", v, f_in, PENCE if item in ("eps", "dps") else GBP)
    put(wsI, f"H{r}", f"LSEG TR.{item.upper()}Mean; latest estimate dated {cd(item, 'FY1')}", f_note)
    CONS[item] = r
    r += 1
NAMES["n_an"] = inp(r, "Number of analysts (EBITDA)", cv("n_analysts", "FY1"), '0', "LSEG TR.EBITDANumOfEst"); r += 2

# History
put(wsI, f"A{r}", "Reported history (LSEG standardised), years to 31 March", f_bold); r += 1
header(wsI, r, ["Item"] + [str(x)[:4] for x in hist.fy_end] + ["Source / note"]); r += 1
wsI.column_dimensions["G"].width = 12
HIST = {}
for col, lab in [("revenue", "Revenue"), ("ebitda", "EBITDA"), ("ebit", "EBIT (statutory, after amortisation)"),
                 ("net_income", "Net income (incl. impairments)"), ("ocf", "Operating cash flow"),
                 ("capex", "Capex (PP&E)"), ("net_debt", "Net debt")]:
    put(wsI, f"A{r}", lab)
    for j, v in enumerate(hist[col]):
        put(wsI, f"{L(2 + j)}{r}", float(v), f_in, GBP)
    HIST[col] = r
    r += 1
put(wsI, f"A{r}", "EBITDA margin")
for j in range(len(hist)):
    c = L(2 + j)
    put(wsI, f"{c}{r}", f"=IF({c}{HIST['revenue']}=0,0,{c}{HIST['ebitda']}/{c}{HIST['revenue']})", f_calc, PCT)
r += 1
put(wsI, f"A{r}", "Cash conversion (operating cash flow / EBITDA)")
for j in range(len(hist)):
    c = L(2 + j)
    put(wsI, f"{c}{r}", f"=IF({c}{HIST['ebitda']}=0,0,{c}{HIST['ocf']}/{c}{HIST['ebitda']})", f_calc, PCT)
put(wsI, f"H{r}", "Operating cash flow is after tax and working capital, before capitalised development", f_note)
r += 2

# DCF assumptions
put(wsI, f"A{r}", "DCF assumptions", f_bold); r += 1
NAMES["rf"] = inp(r, "Risk-free rate (UK 10-year gilt)", 0.053, PCT,
                  "UK 10y gilt ~5.2-5.35% in mid-Nov 2026 (Trading Economics, 13-16 Nov 2026)", key=True); r += 1
NAMES["erp"] = inp(r, "Equity risk premium", 0.05, PCT, "Assumption: 5% is the usual practitioner range midpoint (4-6%)", key=True); r += 1
try:
    lseg_beta = cv("Beta (LSEG WACC beta)", "now")
except (IndexError, KeyError):
    lseg_beta = float("nan")
beta_v = 1.10
beta_note = (f"Judgement. LSEG's regression beta is {lseg_beta:.2f} ({DATA_DATE}), but a raw beta for a small, "
             "thinly traded stock whose moves are mostly company-specific understates its risk. 1.10 is more "
             "conservative; the WACC rows of the DCF sensitivity show the effect of a lower beta")
NAMES["beta"] = inp(r, "Equity beta", beta_v, '0.00', beta_note, key=True); r += 1
put(wsI, f"A{r}", "Cost of equity (CAPM)")
put(wsI, f"B{r}", f"={NAMES['rf']}+{NAMES['beta']}*{NAMES['erp']}", f_calc, PCT)
put(wsI, f"H{r}", "= risk-free + beta x equity risk premium", f_note); NAMES["ke"] = f"Inputs!$B${r}"; r += 1
NAMES["kd"] = inp(r, "Pre-tax cost of debt", 0.075, PCT, "Assumption: Bank Rate 4.0% (BoE, 5 Nov 2026) + 3.5% corporate margin"); r += 1
NAMES["tax"] = inp(r, "Tax rate", 0.25, PCT, "UK corporation tax main rate 25%"); r += 1
NAMES["dw"] = inp(r, "Debt / (debt + equity), target", 0.20, PCT, "Assumption: GBG's current mix is ~20% (net debt 82.5 / EV 403)"); r += 1
put(wsI, f"A{r}", "WACC")
put(wsI, f"B{r}", f"=(1-{NAMES['dw']})*{NAMES['ke']}+{NAMES['dw']}*{NAMES['kd']}*(1-{NAMES['tax']})", f_calc, PCT,
    fill_key)
put(wsI, f"H{r}", "= E/V x cost of equity + D/V x cost of debt x (1 - tax)", f_note); NAMES["wacc"] = f"Inputs!$B${r}"; r += 1
NAMES["g"] = inp(r, "Terminal growth rate", 0.025, PCT, "Assumption: long-run nominal growth (~2% inflation + small real growth)", key=True); r += 1
NAMES["g30"] = inp(r, "EBITDA growth FY30E", 0.055, PCT, "Assumption: fades from FY29E consensus growth (7.4%) towards terminal"); r += 1
NAMES["g31"] = inp(r, "EBITDA growth FY31E", 0.04, PCT, "Assumption: continued fade"); r += 1
NAMES["int_hist"] = inp(r, "Interest rate on GBG's existing net debt", 0.07, PCT,
                        "Assumption, used only to turn consensus FCF (after interest) into unlevered FCF"); r += 2

# LBO assumptions
put(wsI, f"A{r}", "LBO assumptions (sponsor view)", f_bold); r += 1
NAMES["range_lo"] = inp(r, "Offer range: low-end premium", 0.35, PCT,
                        "Assumption: lower end of UK take-private premiums (dataset median 36.7%)", key=True); r += 1
NAMES["prem"] = inp(r, "Offer premium to undisturbed price", 0.40, PCT,
                    "Median premium in 18 UK PE take-privates 2023-26 = 41% (scripts/14 calibration)", key=True); r += 1
NAMES["lev"] = inp(r, "Senior debt (x FY27E EBITDA)", 4.0, MULT,
                   "Council decision 26 Nov 2026: 4.0x base (impairment, CFO leaving, Fraud -29%); 3.5-5.0x on LBO sheet", key=True); r += 1
NAMES["ltv"] = inp(r, "Maximum debt / entry EV", 0.75, PCT, "Assumption: lenders rarely fund more than ~75% of EV"); r += 1
NAMES["rate"] = inp(r, "Interest rate on LBO debt", 0.10, PCT,
                    "Assumption: unitranche ~SONIA (~4%) + 6% margin; Bank Rate 4.0% (BoE, Nov 2026)", key=True); r += 1
NAMES["cir"] = inp(r, "Interest deductible for tax (max % of EBITDA)", 0.30, PCT,
                   "UK Corporate Interest Restriction: net interest deductions capped at 30% of tax-EBITDA"); r += 1
NAMES["fees"] = inp(r, "Transaction fees (% of entry EV)", 0.03, PCT, "Assumption: advisory, financing and stamp duty (0.5% on shares)"); r += 1
NAMES["min_cash"] = inp(r, "Minimum cash funded at completion", 10.0, GBP, "Assumption: operating cash buffer (no revolver modelled); returned at exit"); r += 1
NAMES["dil"] = inp(r, "Fully diluted shares at the offer (m)", 234.0, NUM,
                   "GBG H1 FY27 guidance: diluted share count ~234m (options and LTIPs vest on a takeover)"); r += 1
NAMES["nd_lev"] = inp(r, "Net debt / EBITDA at completion (31 Mar 2027)", 1.0, MULT,
                      "GBG H1 FY27 results: management expects leverage to fall towards ~1.0x by year end (from 1.47x). "
                      "Consensus (GBP 46m) partly predates the results; H1 actual GBP 98.9m. No buybacks once an offer is made (Rule 21)", key=True); r += 1
NAMES["exit_adj"] = inp(r, "Exit multiple vs entry multiple", -0.10, PCT,
                        "Council decision: exit below entry. The entry multiple includes the takeover premium, which a "
                        "future buyer will not necessarily pay again; -10% gives ~7.5x", key=True); r += 1
NAMES["mip"] = inp(r, "Management incentive plan (% of exit equity)", 0.10, PCT,
                   "Assumption: typical 10-15% 'sweet equity' for management; reduces the sponsor's share"); r += 1
NAMES["hurdle"] = inp(r, "Sponsor target IRR", 0.20, PCT,
                      "Typical PE target; our simple model gives a median 11% on 18 real UK deals (see Screen tab)"); r += 1
NAMES["g32"] = inp(r, "EBITDA growth FY32E", 0.03, PCT, "Assumption: mature growth in the exit year"); r += 1
NAMES["g_down"] = inp(r, "Downside case: EBITDA growth a year from FY27E", 0.03, PCT,
                      "Assumption: revenue +2% a year (FY27 guidance 1-3%) with a slow margin recovery, instead of consensus (+12% in FY28)"); r += 1
NAMES["syn"] = inp(r, "Trade-buyer cost synergies (% of GBG cost base)", 0.05, PCT,
                   "Assumption: overlapping sales, platform and listing costs; cost base = revenue - EBITDA"); r += 1
NAMES["syn_share"] = inp(r, "Share of synergy value paid to GBG shareholders", 0.5, PCT,
                         "Assumption: buyers typically pay away about half of synergies"); r += 1
wsI.freeze_panes = "A4"

# =======================================================================================
# DCF
# =======================================================================================
wsD = sheet("DCF", [40, 13, 13, 13, 13, 13, 4, 50])
title(wsD, "Discounted cash flow (unlevered), GBP millions",
      "Valuation date 31 Mar 2026 (start of FY27); cash flows at year end. FY27-29 = consensus, FY30-31 = assumed fade.")
yrs = ["FY27E", "FY28E", "FY29E", "FY30E", "FY31E"]
header(wsD, 4, ["GBP m"] + yrs + ["", "Note"])
I = lambda row, col: f"Inputs!{col}{row}"
rows = {}
R = 5
put(wsD, f"A{R}", "EBITDA")
for j in range(5):
    c = L(2 + j)
    if j < 3:
        put(wsD, f"{c}{R}", f"={I(CONS['ebitda'], L(2 + j))}", f_link, GBP)
    else:
        g = NAMES["g30"] if j == 3 else NAMES["g31"]
        put(wsD, f"{c}{R}", f"={L(1 + j)}{R}*(1+{g})", f_calc, GBP)
put(wsD, f"H{R}", "FY27-29 consensus; then assumed growth", f_note); rows["ebitda"] = R; R += 1
put(wsD, f"A{R}", "EBITDA growth")
for j in range(1, 5):
    c = L(2 + j)
    put(wsD, f"{c}{R}", f"={c}{rows['ebitda']}/{L(1 + j)}{rows['ebitda']}-1", f_calc, PCT)
R += 1
put(wsD, f"A{R}", "Consensus FCF (after interest and tax)")
for j in range(3):
    put(wsD, f"{L(2 + j)}{R}", f"={I(CONS['fcf'], L(2 + j))}", f_link, GBP)
rows["fcf"] = R; R += 1
put(wsD, f"A{R}", "Opening net debt")
put(wsD, f"B{R}", f"={NAMES['nd']}", f_link, GBP)
for j in range(1, 3):
    put(wsD, f"{L(2 + j)}{R}", f"={I(CONS['net_debt'], L(1 + j))}", f_link, GBP)
put(wsD, f"H{R}", "FY27 opening = reported Mar 2026; then consensus year-end net debt", f_note)
rows["ond"] = R; R += 1
put(wsD, f"A{R}", "+ After-tax interest on net debt")
for j in range(3):
    c = L(2 + j)
    put(wsD, f"{c}{R}", f"={c}{rows['ond']}*{NAMES['int_hist']}*(1-{NAMES['tax']})", f_calc, GBP)
rows["ati"] = R; R += 1
put(wsD, f"A{R}", "Unlevered free cash flow (UFCF)", f_bold)
for j in range(5):
    c = L(2 + j)
    if j < 3:
        put(wsD, f"{c}{R}", f"={c}{rows['fcf']}+{c}{rows['ati']}", f_calc, GBP)
    else:
        put(wsD, f"{c}{R}", f"={c}{rows['ebitda']}*{L(1 + j)}{R + 1}", f_calc, GBP)
put(wsD, f"H{R}", "FY27 includes the one-off GBP 6m GBG Go investment", f_note)
rows["ufcf"] = R; R += 1
put(wsD, f"A{R}", "UFCF / EBITDA (cash conversion)")
for j in range(5):
    c = L(2 + j)
    if j < 3:
        put(wsD, f"{c}{R}", f"={c}{rows['ufcf']}/{c}{rows['ebitda']}", f_calc, PCT)
    else:
        put(wsD, f"{c}{R}", f"={L(1 + j)}{R}", f_calc, PCT)
put(wsD, f"H{R}", "FY30-31 held at the FY29E level", f_note)
rows["conv"] = R
# fix forward references for FY30/31 UFCF (they use the conversion of the previous year)
for j in (3, 4):
    c = L(2 + j)
    wsD[f"{c}{rows['ufcf']}"] = f"={c}{rows['ebitda']}*{L(1 + j)}{rows['conv']}"
    wsD[f"{c}{rows['ufcf']}"].font, wsD[f"{c}{rows['ufcf']}"].number_format = f_calc, GBP
R += 1
put(wsD, f"A{R}", "Discount period (years)")
for j in range(5):
    put(wsD, f"{L(2 + j)}{R}", j + 1, f_in, '0')
rows["t"] = R; R += 1
put(wsD, f"A{R}", "Discount factor")
for j in range(5):
    c = L(2 + j)
    put(wsD, f"{c}{R}", f"=1/(1+{NAMES['wacc']})^{c}{rows['t']}", f_calc, '0.000')
rows["df"] = R; R += 1
put(wsD, f"A{R}", "Present value of UFCF")
for j in range(5):
    c = L(2 + j)
    put(wsD, f"{c}{R}", f"={c}{rows['ufcf']}*{c}{rows['df']}", f_calc, GBP)
rows["pv"] = R; R += 2

V = {}
def line(label, formula, fmt=GBP, note="", bold=False, key=False):
    global R
    put(wsD, f"A{R}", label, f_bold if bold else f_calc)
    put(wsD, f"B{R}", formula, f_calc, fmt, fill_key if key else None, bold=bold)
    if note:
        put(wsD, f"H{R}", note, f_note)
    R += 1
    return f"DCF!$B${R - 1}"

V["wacc"] = line("WACC", f"={NAMES['wacc']}", PCT, "From Inputs")
V["g"] = line("Terminal growth", f"={NAMES['g']}", PCT)
V["sum_pv"] = line("Sum of PV of UFCF (FY27-31)", f"=SUM(B{rows['pv']}:F{rows['pv']})")
V["tv"] = line("Terminal value at FY31 (Gordon growth)", f"=F{rows['ufcf']}*(1+{V['g']})/({V['wacc']}-{V['g']})",
               note="= UFCF FY31 x (1 + g) / (WACC - g)")
V["pv_tv"] = line("PV of terminal value", f"={V['tv']}*F{rows['df']}")
V["ev"] = line("Enterprise value", f"={V['sum_pv']}+{V['pv_tv']}", bold=True)
V["tv_share"] = line("Terminal value as % of EV", f"={V['pv_tv']}/{V['ev']}", PCT,
                     "Sense check: 60-80% is normal for a mature business")
V["ev_mult"] = line("Implied EV / FY27E EBITDA", f"={V['ev']}/B{rows['ebitda']}", MULT)
V["nd"] = line("Less: net debt (Mar 2026)", f"={NAMES['nd']}")
V["eq"] = line("Equity value", f"={V['ev']}-{V['nd']}", bold=True)
V["pps"] = line("Value per share (p)", f"={V['eq']}/{NAMES['shares']}*100", PENCE, bold=True, key=True)
V["updown"] = line("Premium / (discount) to current price", f"={V['pps']}/{NAMES['price']}-1", PCT)
R += 1

# Sensitivity: WACC x terminal growth (closed form, so it stays live)
put(wsD, f"A{R}", "Value per share (p): WACC (down) x terminal growth (across)", f_bold); R += 1
gs = [0.015, 0.02, 0.025, 0.03, 0.035]
ws_ = [-0.02, -0.01, 0.0, 0.01, 0.02]
put(wsD, f"A{R}", "WACC \\ g", f_bold)
for j, g in enumerate(gs):
    put(wsD, f"{L(2 + j)}{R}", g, f_in, PCT, fill_sub)
sens_top = R
R += 1
ufcf_rng = f"$B${rows['ufcf']}:$F${rows['ufcf']}"
t_rng = f"$B${rows['t']}:$F${rows['t']}"
for i, dw in enumerate(ws_):
    put(wsD, f"A{R}", f"={NAMES['wacc']}+({dw})", f_calc, PCT, fill_sub)
    for j in range(5):
        c = L(2 + j)
        w, g = f"$A{R}", f"{c}${sens_top}"
        put(wsD, f"{c}{R}",
            f"=(SUMPRODUCT({ufcf_rng},1/(1+{w})^{t_rng})+$F${rows['ufcf']}*(1+{g})/({w}-{g})/(1+{w})^5"
            f"-{NAMES['nd']})/{NAMES['shares']}*100", f_calc, PENCE)
    R += 1
sens_rows = (sens_top + 1, R - 1)
R += 1
put(wsD, f"A{R}", "Market-implied: the terminal growth that justifies today's price at the base WACC", f_bold); R += 1
V["implied_g"] = line("Implied terminal growth (approx.)",
                      f"=(({NAMES['ev']}-{V['sum_pv']})*(1+{V['wacc']})^5*{V['wacc']}-F{rows['ufcf']})/(F{rows['ufcf']}+({NAMES['ev']}-{V['sum_pv']})*(1+{V['wacc']})^5)",
                      PCT, "Solves EV_today = sum PV + PV(TV) for g. Negative = market expects decline")

# =======================================================================================
# Comps
# =======================================================================================
wsC = sheet("Comps", [34, 12, 14, 9, 10, 10, 10, 10, 10, 10, 10, 10, 10, 9, 9])
title(wsC, "Trading comparables (GBP millions). FY1 = each company's next financial year-end (not calendarised)",
      f"Source: LSEG Workspace consensus and market data, {DATA_DATE}. EV = market cap + net debt (LSEG).")
cols = ["Company", "Code", "Country", "Mkt cap", "Net debt", "EV", "Rev FY1", "Rev FY2", "EBITDA FY1", "EBITDA FY2",
        "EV/EBITDA FY1", "EV/EBITDA FY2", "EV/Rev FY1", "Rev growth", "EBITDA margin"]
header(wsC, 4, cols)
R = 5
group_ranges = {}
for gname, rics in GROUPS.items():
    put(wsC, f"A{R}", gname, f_bold, fill=fill_sub)
    for k in range(2, 16):
        wsC.cell(row=R, column=k).fill = fill_sub
    R += 1
    start = R
    for ric in rics:
        x = pr[pr.ric == ric]
        if x.empty or pd.isna(x.iloc[0].get("ebitda_FY1")):
            continue
        x = x.iloc[0]
        put(wsC, f"A{R}", str(x["name"]))
        put(wsC, f"B{R}", ric)
        put(wsC, f"C{R}", str(x.get("country", "")))
        put(wsC, f"D{R}", float(x.mcap), f_in, GBP0)
        put(wsC, f"E{R}", float(x.net_debt), f_in, GBP0)
        put(wsC, f"F{R}", f"=D{R}+E{R}", f_calc, GBP0)
        for col, key in zip("GHIJ", ["revenue_FY1", "revenue_FY2", "ebitda_FY1", "ebitda_FY2"]):
            put(wsC, f"{col}{R}", float(x[key]), f_in, GBP)
        put(wsC, f"K{R}", f"=IF(I{R}>0,F{R}/I{R},\"n/m\")", f_calc, MULT)
        put(wsC, f"L{R}", f"=IF(J{R}>0,F{R}/J{R},\"n/m\")", f_calc, MULT)
        put(wsC, f"M{R}", f"=IF(G{R}>0,F{R}/G{R},\"n/m\")", f_calc, MULT)
        put(wsC, f"N{R}", f"=IF(G{R}>0,H{R}/G{R}-1,\"n/m\")", f_calc, PCT)
        put(wsC, f"O{R}", f"=IF(G{R}>0,I{R}/G{R},\"n/m\")", f_calc, PCT)
        R += 1
    group_ranges[gname] = (start, R - 1)
    R += 1

core = [group_ranges[g] for g in list(GROUPS)[:2]]
core_rng = lambda col: f"{col}{core[0][0]}:{col}{core[1][1]}"      # contiguous; sub-header/blank rows are ignored
put(wsC, f"A{R}", "Core peer set (specialists + UK software): statistics", f_bold); R += 1
STAT = {}
for lab, fn in [("Maximum", "MAX"), ("75th percentile", "QUARTILE3"), ("Median", "MEDIAN"),
                ("25th percentile", "QUARTILE1"), ("Minimum", "MIN")]:
    put(wsC, f"A{R}", lab)
    for col in "KLMNO":
        if fn.startswith("QUARTILE"):
            f = f"=QUARTILE({core_rng(col)},{fn[-1]})"
        else:
            f = f"={fn}({core_rng(col)})"
        put(wsC, f"{col}{R}", f, f_calc, MULT if col in "KLM" else PCT)
    STAT[lab] = R
    R += 1
R += 1
# GBG row
put(wsC, f"A{R}", "GB Group (target)", f_bold)
put(wsC, f"B{R}", "GBGP.L")
put(wsC, f"D{R}", f"={NAMES['mcap']}", f_link, GBP0)
put(wsC, f"E{R}", f"={NAMES['nd']}", f_link, GBP0)
put(wsC, f"F{R}", f"=D{R}+E{R}", f_calc, GBP0)
for col, (it, cl) in zip("GHIJ", [("revenue", "B"), ("revenue", "C"), ("ebitda", "B"), ("ebitda", "C")]):
    put(wsC, f"{col}{R}", f"={I(CONS[it], cl)}", f_link, GBP)
put(wsC, f"K{R}", f"=F{R}/I{R}", f_calc, MULT)
put(wsC, f"L{R}", f"=F{R}/J{R}", f_calc, MULT)
put(wsC, f"M{R}", f"=F{R}/G{R}", f_calc, MULT)
put(wsC, f"N{R}", f"=H{R}/G{R}-1", f_calc, PCT)
put(wsC, f"O{R}", f"=I{R}/G{R}", f_calc, PCT)
gbg_row = R
R += 1
put(wsC, f"A{R}", "GBG discount to core peer median (EV/EBITDA FY1)")
put(wsC, f"K{R}", f"=K{gbg_row}/K{STAT['Median']}-1", f_calc, PCT)
R += 2

put(wsC, f"A{R}", "Implied GBG value per share (p) from EV/EBITDA FY1", f_bold); R += 1
header(wsC, R, ["", "Multiple", "Implied EV", "Equity", "Per share (p)"]); R += 1
CI = {}
for lab in ["Minimum", "25th percentile", "Median", "75th percentile"]:
    put(wsC, f"A{R}", lab)
    put(wsC, f"B{R}", f"=K{STAT[lab]}", f_calc, MULT)
    put(wsC, f"C{R}", f"=B{R}*I{gbg_row}", f_calc, GBP)
    put(wsC, f"D{R}", f"=C{R}-{NAMES['nd']}", f_calc, GBP)
    put(wsC, f"E{R}", f"=D{R}/{NAMES['shares']}*100", f_calc, PENCE)
    CI[lab] = f"Comps!$E${R}"
    R += 1
put(wsC, f"A{R + 1}",
    "Note: GBG trades below every core peer because FY27 guidance was cut to 1-3% revenue growth (peers' median "
    "growth is higher). The peer range is an upper reference for a recovered GBG, not a fair value for today.",
    f_note)
wsC.freeze_panes = "B5"

# =======================================================================================
# Precedents
# =======================================================================================
wsP = sheet("Precedents", [30, 9, 24, 10, 11, 10, 11, 10, 10, 10, 11, 11, 11, 10, 10, 11])
title(wsP, "Precedent transactions: UK software, data and tech-enabled take-privates, 2023-2026 (GBP millions)",
      "Offer value and premium: deal dataset (Ashurst, HSF, Rule 2.7 announcements). Net debt, LTM EBITDA and "
      "revenue: last accounts published before 1 Jan of the bid year (LSEG). FY1 EBITDA: consensus at 1 Jan of the bid year.")
header(wsP, 4, ["Target", "Quarter", "Bidder", "Type", "Offer equity", "Net debt", "Offer EV", "LTM revenue",
                "LTM EBITDA", "FY1 EBITDA", "EV / LTM EBITDA", "EV / FY1 EBITDA", "EV / LTM rev", "Premium",
                "Use multiple?", "EV/FY1 (used)"])
R = 5
p0 = R
for x in prec.itertuples():
    put(wsP, f"A{R}", x.target)
    put(wsP, f"B{R}", x.quarter)
    put(wsP, f"C{R}", x.bidder)
    put(wsP, f"D{R}", x.type)
    put(wsP, f"E{R}", float(x.offer_equity), f_in, GBP0)
    put(wsP, f"F{R}", float(x.net_debt), f_in, GBP0)
    put(wsP, f"G{R}", f"=E{R}+F{R}", f_calc, GBP0)
    put(wsP, f"H{R}", float(x.revenue_ltm), f_in, GBP)
    put(wsP, f"I{R}", float(x.ebitda_ltm), f_in, GBP)
    put(wsP, f"J{R}", float(x.ebitda_fy1), f_in, GBP)
    put(wsP, f"K{R}", f"=IF(I{R}>0,G{R}/I{R},\"n/m\")", f_calc, MULT)
    put(wsP, f"L{R}", f"=IF(J{R}>0,G{R}/J{R},\"n/m\")", f_calc, MULT)
    put(wsP, f"M{R}", f"=IF(H{R}>0,G{R}/H{R},\"n/m\")", f_calc, MULT)
    put(wsP, f"N{R}", float(x.premium), f_in, PCT)
    put(wsP, f"O{R}", f"=IF(AND(ISNUMBER(K{R}),K{R}<=30),\"Yes\",\"No\")", f_calc, None)
    put(wsP, f"P{R}", f"=IF(O{R}=\"Yes\",L{R},\"\")", f_calc, MULT)
    R += 1
p1 = R - 1
R += 1
PS = {}
for lab, fn in [("75th percentile", "Q3"), ("Median", "MED"), ("25th percentile", "Q1")]:
    put(wsP, f"A{R}", lab, f_bold)
    for col in "KLMNP":
        rng = f"{col}{p0}:{col}{p1}"
        f = {"Q3": f"=QUARTILE({rng},3)", "MED": f"=MEDIAN({rng})", "Q1": f"=QUARTILE({rng},1)"}[fn]
        put(wsP, f"{col}{R}", f, f_calc, PCT if col == "N" else MULT)
    PS[lab] = R
    R += 1
put(wsP, f"A{R}", "Rule: a deal's EBITDA multiple is used only if EV / LTM EBITDA <= 30x. Above that the buyer was "
                  "paying for growth or for earnings that were temporarily depressed or reshaped by disposals "
                  "(Darktrace, Pinewood, Ascential), which says little about a low-growth company like GBG. "
                  "Premiums use all seven deals.", f_note)
R += 2
put(wsP, f"A{R}", "Implied GBG value per share (p)", f_bold); R += 1
header(wsP, R, ["Method", "Statistic", "Input", "Implied EV / equity", "Per share (p)"]); R += 1
PI = {}
for lab in ["25th percentile", "Median", "75th percentile"]:
    put(wsP, f"A{R}", "EV / FY1 EBITDA")
    put(wsP, f"B{R}", lab)
    put(wsP, f"C{R}", f"=P{PS[lab]}", f_calc, MULT)
    put(wsP, f"D{R}", f"=C{R}*{I(CONS['ebitda'], 'B')}-{NAMES['nd']}", f_calc, GBP)
    put(wsP, f"E{R}", f"=D{R}/{NAMES['shares']}*100", f_calc, PENCE)
    PI[("mult", lab)] = f"Precedents!$E${R}"
    R += 1
for lab in ["25th percentile", "Median", "75th percentile"]:
    put(wsP, f"A{R}", "Premium to undisturbed price")
    put(wsP, f"B{R}", lab)
    put(wsP, f"C{R}", f"=N{PS[lab]}", f_calc, PCT)
    put(wsP, f"D{R}", f"={NAMES['mcap']}*(1+C{R})", f_calc, GBP)
    put(wsP, f"E{R}", f"={NAMES['price']}*(1+C{R})", f_calc, PENCE)
    PI[("prem", lab)] = f"Precedents!$E${R}"
    R += 1

# =======================================================================================
# LBO
# =======================================================================================
wsL = sheet("LBO", [42, 13, 13, 13, 13, 13, 13, 4, 52])
title(wsL, "Leveraged buyout: could a private-equity buyer pay a premium and still earn its return? (GBP millions)",
      "Completion assumed 31 Mar 2027 (end of FY27); 5-year hold to 31 Mar 2032. All spare cash repays debt.")
LV = {}
R = 4
put(wsL, f"A{R}", "Entry", f_bold); R += 1


def lrow(label, formula, fmt=GBP, note="", bold=False, key=False, col="B"):
    global R
    put(wsL, f"A{R}", label, f_bold if bold else f_calc)
    put(wsL, f"{col}{R}", formula, f_calc, fmt, fill_key if key else None, bold=bold)
    if note:
        put(wsL, f"I{R}", note, f_note)
    R += 1
    return f"LBO!${col}${R - 1}"

LV["prem"] = lrow("Offer premium", f"={NAMES['prem']}", PCT, "Inputs")
LV["offer_p"] = lrow("Offer price per share (p)", f"={NAMES['price']}*(1+{LV['prem']})", PENCE, bold=True, key=True)
LV["vs_hi"] = lrow("Offer price vs 52-week high", f"={LV['offer_p']}/{NAMES['hi52']}-1", PCT,
                   "Negative = offer below the 52-week high: a board may resist")
LV["eq"] = lrow("Equity purchase price (fully diluted shares)", f"={LV['offer_p']}/100*{NAMES['dil']}")
LV["nd0"] = lrow("Net debt refinanced at completion (31 Mar 2027)",
                 f"={NAMES['nd_lev']}*{I(CONS['ebitda'], 'B')}", GBP,
                 "Management's ~1.0x year-end leverage guidance x FY27E EBITDA")
LV["ev"] = lrow("Entry enterprise value", f"={LV['eq']}+{LV['nd0']}", bold=True)
LV["e0"] = lrow("FY27E EBITDA (entry)", f"={I(CONS['ebitda'], 'B')}")
LV["entry_mult"] = lrow("Entry EV / EBITDA", f"={LV['ev']}/{LV['e0']}", MULT)
LV["exit_mult"] = lrow("Exit EV / EBITDA (entry multiple x (1 + adjustment))",
                       f"={LV['entry_mult']}*(1+{NAMES['exit_adj']})", MULT, "Below entry: no multiple expansion", key=True)
LV["fees"] = lrow("Fees", f"={LV['ev']}*{NAMES['fees']}")
R += 1
put(wsL, f"A{R}", "Sources and uses", f_bold); R += 1
header(wsL, R, ["Uses", "GBP m", "% total", "", "Sources", "GBP m", "% total"]); R += 1
su = R
put(wsL, f"A{R}", "Purchase of equity"); put(wsL, f"B{R}", f"={LV['eq']}", f_calc, GBP)
put(wsL, f"E{R}", "Senior debt (unitranche)")
put(wsL, f"F{R}", f"=MIN({NAMES['lev']}*{LV['e0']},{NAMES['ltv']}*{LV['ev']})", f_calc, GBP)
R += 1
put(wsL, f"A{R}", "Refinance existing net debt"); put(wsL, f"B{R}", f"={LV['nd0']}", f_calc, GBP)
put(wsL, f"E{R}", "Sponsor equity (balancing item)")
put(wsL, f"F{R}", f"=B{su + 4}-F{su}", f_calc, GBP)
R += 1
put(wsL, f"A{R}", "Fees"); put(wsL, f"B{R}", f"={LV['fees']}", f_calc, GBP); R += 1
put(wsL, f"A{R}", "Minimum cash"); put(wsL, f"B{R}", f"={NAMES['min_cash']}", f_link, GBP); R += 1
put(wsL, f"A{R}", "Total uses", f_bold); put(wsL, f"B{R}", f"=SUM(B{su}:B{su + 3})", f_calc, GBP, bold=True)
put(wsL, f"E{R}", "Total sources", f_bold); put(wsL, f"F{R}", f"=F{su}+F{su + 1}", f_calc, GBP, bold=True)
for kk in range(4):
    put(wsL, f"C{su + kk}", f"=B{su + kk}/$B${su + 4}", f_calc, PCT)
for kk in range(2):
    put(wsL, f"G{su + kk}", f"=F{su + kk}/$F${su + 4}", f_calc, PCT)
LV["debt0"] = f"LBO!$F${su}"
LV["equity0"] = f"LBO!$F${su + 1}"
R += 1
LV["lev_x"] = lrow("Opening leverage (debt / FY27E EBITDA)", f"={LV['debt0']}/{LV['e0']}", MULT)
LV["cover"] = lrow("Year-1 interest cover (FY28E EBITDA / interest)", f"=C{R + 4}/({LV['debt0']}*{NAMES['rate']})", MULT,
                   "Lenders usually want at least ~2.0x")
R += 1

put(wsL, f"A{R}", "Operating and debt schedule (base case: consensus to FY29, then fade)", f_bold); R += 1
lyrs = ["FY27E", "FY28E", "FY29E", "FY30E", "FY31E", "FY32E"]
header(wsL, R, ["GBP m"] + lyrs + ["", "Note"]); R += 1
SR = {}
put(wsL, f"A{R}", "EBITDA")
for j in range(6):
    c = L(2 + j)
    if j <= 4:
        put(wsL, f"{c}{R}", f"=DCF!{L(2 + j)}{rows['ebitda']}", f_link, GBP)
    else:
        put(wsL, f"{c}{R}", f"=F{R}*(1+{NAMES['g32']})", f_calc, GBP)
put(wsL, f"I{R}", "FY27-31 from the DCF sheet; FY32 at the assumed exit-year growth", f_note)
SR["ebitda"] = R; R += 1
put(wsL, f"A{R}", "Cash conversion (unlevered FCF / EBITDA)")
for j in range(1, 6):
    put(wsL, f"{L(2 + j)}{R}", f"=DCF!{L(2 + min(j, 4))}{rows['conv']}", f_link, PCT)
put(wsL, f"I{R}", "From the DCF (FY32 uses FY31). Differs from management's ~90%, which is operating cash / adjusted operating profit before tax and capex", f_note)
SR["conv"] = R; R += 1
put(wsL, f"A{R}", "Unlevered FCF")
for j in range(1, 6):
    c = L(2 + j)
    put(wsL, f"{c}{R}", f"={c}{SR['ebitda']}*{c}{SR['conv']}", f_calc, GBP)
SR["ufcf"] = R; R += 1


def debt_rows(label_prefix, d0_formula, ebitda_row, ufcf_row):
    """Opening debt, interest, tax saved (capped by CIR), cash to repay, closing debt. Returns closing-debt row."""
    global R
    o = R
    for i, lab in enumerate(["Opening debt", "Interest", "Tax saved on interest (capped at 30% of EBITDA)",
                             "Cash available to repay debt", "Closing debt", "Debt / EBITDA"]):
        put(wsL, f"A{o + i}", f"{label_prefix}{lab}", f_bold if lab == "Closing debt" else f_calc)
    put(wsL, f"B{o + 4}", d0_formula, f_calc, GBP, bold=True)
    put(wsL, f"B{o + 5}", f"=B{o + 4}/B{ebitda_row}", f_calc, MULT)
    for j in range(1, 6):
        c, pc = L(2 + j), L(1 + j)
        put(wsL, f"{c}{o}", f"={pc}{o + 4}", f_calc, GBP)
        put(wsL, f"{c}{o + 1}", f"=MAX({c}{o},0)*{NAMES['rate']}", f_calc, GBP)
        put(wsL, f"{c}{o + 2}", f"=MIN({c}{o + 1},{NAMES['cir']}*{c}{ebitda_row})*{NAMES['tax']}", f_calc, GBP)
        put(wsL, f"{c}{o + 3}", f"={c}{ufcf_row}-{c}{o + 1}+{c}{o + 2}", f_calc, GBP)
        put(wsL, f"{c}{o + 4}", f"={c}{o}-{c}{o + 3}", f_calc, GBP, bold=True)
        put(wsL, f"{c}{o + 5}", f"={c}{o + 4}/{c}{ebitda_row}", f_calc, MULT)
    R = o + 7
    return o + 4

SR["close"] = debt_rows("", f"={LV['debt0']}", SR["ebitda"], SR["ufcf"])
put(wsL, f"I{SR['close']}", "Negative = net cash builds up after the debt is repaid. Interest is on opening debt", f_note)

put(wsL, f"A{R}", "Exit and returns (31 Mar 2032)", f_bold); R += 1
LV["exit_ev"] = lrow("Exit EV (exit multiple x FY32E EBITDA)", f"={LV['exit_mult']}*G{SR['ebitda']}")
LV["exit_eq"] = lrow("Exit equity (EV - closing debt + minimum cash)", f"={LV['exit_ev']}-G{SR['close']}+{NAMES['min_cash']}")
LV["sp_eq"] = lrow("Sponsor's share after management incentive plan", f"={LV['exit_eq']}*(1-{NAMES['mip']})")
LV["mom"] = lrow("Money multiple (MoM)", f"={LV['sp_eq']}/{LV['equity0']}", MULT, bold=True)
LV["irr"] = lrow("IRR", f"=IF({LV['mom']}>0,{LV['mom']}^(1/5)-1,-1)", PCT, bold=True, key=True)
LV["clears"] = lrow("Clears the sponsor's target IRR?", f"=IF({LV['irr']}>={NAMES['hurdle']},\"Yes\",\"No\")", None)
R += 1


def max_price(irr_cell, d0, d5, exit_mult, exit_ebitda):
    """Offer price (p) at which the sponsor earns exactly irr_cell, given the debt path (which does not depend on
    the price unless the 75% LTV cap binds). Uses = (equity + net debt) x (1 + fees) + min cash = debt + sponsor equity."""
    sponsor_exit = f"(({exit_mult})*{exit_ebitda}-{d5}+{NAMES['min_cash']})*(1-{NAMES['mip']})"
    eq0 = f"({sponsor_exit}/(1+{irr_cell})^5)"
    return f"=(({eq0}+{d0}-{NAMES['min_cash']})/(1+{NAMES['fees']})-{LV['nd0']})/{NAMES['dil']}*100"

put(wsL, f"A{R}", "Maximum price a sponsor can pay (solved exactly; debt path does not depend on price)", f_bold); R += 1
BASE_D0, BASE_D5, BASE_X = LV["debt0"], f"$G${SR['close']}", f"$G${SR['ebitda']}"
LV["pmax_h"] = lrow("Max offer price at the target IRR (p)",
                    max_price(NAMES["hurdle"], BASE_D0, BASE_D5, LV["exit_mult"], BASE_X), PENCE, bold=True, key=True)
LV["pmax_h_prem"] = lrow("  = premium to undisturbed price", f"={LV['pmax_h']}/{NAMES['price']}-1", PCT)
put(wsL, f"A{R}", "Price (p) at sponsor IRR of:", f_bold)
irr_levels = [0.25, 0.225, 0.20, 0.175, 0.15]
for j, v in enumerate(irr_levels):
    put(wsL, f"{L(2 + j)}{R}", v, f_in, PCT, fill_sub)
irr_row = R
R += 1
put(wsL, f"A{R}", "Base case")
for j in range(5):
    c = L(2 + j)
    put(wsL, f"{c}{R}", max_price(f"{c}${irr_row}", BASE_D0, BASE_D5, LV["exit_mult"], BASE_X), f_calc, PENCE)
LV["p_irr_row"] = R
R += 1
p_irr_down_row = R      # filled after the downside schedule exists
R += 2

# Downside case: EBITDA grows at guidance-level rates from FY27E
put(wsL, f"A{R}", "Downside case: EBITDA grows at the downside rate from FY27E (same cash conversion)", f_bold); R += 1
header(wsL, R, ["GBP m"] + lyrs + ["", "Note"]); R += 1
DR = {}
put(wsL, f"A{R}", "EBITDA (downside)")
put(wsL, f"B{R}", f"=B{SR['ebitda']}", f_calc, GBP)
for j in range(1, 6):
    put(wsL, f"{L(2 + j)}{R}", f"={L(1 + j)}{R}*(1+{NAMES['g_down']})", f_calc, GBP)
DR["ebitda"] = R; R += 1
put(wsL, f"A{R}", "Unlevered FCF (downside)")
for j in range(1, 6):
    c = L(2 + j)
    put(wsL, f"{c}{R}", f"={c}{DR['ebitda']}*{c}{SR['conv']}", f_calc, GBP)
DR["ufcf"] = R; R += 1
DR["close"] = debt_rows("Downside: ", f"={LV['debt0']}", DR["ebitda"], DR["ufcf"])
DOWN_D5, DOWN_X = f"$G${DR['close']}", f"$G${DR['ebitda']}"
LV["irr_down"] = lrow("Downside IRR at the base premium",
                      f"=IF(({LV['exit_mult']}*{DOWN_X}-{DOWN_D5}+{NAMES['min_cash']})>0,"
                      f"(({LV['exit_mult']}*{DOWN_X}-{DOWN_D5}+{NAMES['min_cash']})*(1-{NAMES['mip']})/{LV['equity0']})^(1/5)-1,-1)",
                      PCT, bold=True)
put(wsL, f"A{p_irr_down_row}", "Downside case")
for j in range(5):
    c = L(2 + j)
    put(wsL, f"{c}{p_irr_down_row}", max_price(f"{c}${irr_row}", BASE_D0, DOWN_D5, LV["exit_mult"], DOWN_X), f_calc, PENCE)
LV["p_irr_down_row"] = p_irr_down_row
R += 1

# Leverage sensitivity: separate debt paths (base operating case)
put(wsL, f"A{R}", "Max price (p) at the target IRR: leverage (down) x exit multiple vs entry (across)", f_bold); R += 1
levs = [3.5, 4.0, 4.5, 5.0]
adjs = [-0.20, -0.10, 0.0, 0.10, 0.20]
put(wsL, f"A{R}", "Closing debt FY32E by leverage (helper rows below the grid)", f_note)
grid_top = R + 1
helper_top = grid_top + len(levs) + 3
put(wsL, f"A{grid_top}", "Leverage \\ exit vs entry", f_bold)
for j, a_ in enumerate(adjs):
    put(wsL, f"{L(2 + j)}{grid_top}", a_, f_in, PCT, fill_sub)
put(wsL, f"A{helper_top - 1}", "Helper: debt paydown by leverage (closing debt each year)", f_bold)
for i, lv in enumerate(levs):
    hr = helper_top + i
    put(wsL, f"A{hr}", lv, f_in, MULT)
    put(wsL, f"B{hr}", f"=MIN($A{hr}*{LV['e0']},{NAMES['ltv']}*{LV['ev']})", f_calc, GBP)
    for j in range(1, 6):
        c, pc = L(2 + j), L(1 + j)
        put(wsL, f"{c}{hr}", f"={pc}{hr}-({c}${SR['ufcf']}-MAX({pc}{hr},0)*{NAMES['rate']}"
                             f"+MIN(MAX({pc}{hr},0)*{NAMES['rate']},{NAMES['cir']}*{c}${SR['ebitda']})*{NAMES['tax']})",
            f_calc, GBP)
    gr = grid_top + 1 + i
    put(wsL, f"A{gr}", lv, f_in, MULT, fill_sub)
    for j in range(5):
        c = L(2 + j)
        put(wsL, f"{c}{gr}", max_price(NAMES["hurdle"], f"$B${hr}", f"$G${hr}",
                                       f"{LV['entry_mult']}*(1+{c}${grid_top})", BASE_X), f_calc, PENCE)
R = helper_top + len(levs) + 1
put(wsL, f"A{R}", "Check: max price at the base leverage and exit (grid) equals the price above", f_note)
put(wsL, f"B{R}", f"=C{grid_top + 2}-{LV['pmax_h']}", f_calc, '0.00')
put(wsL, f"I{R}", "Should be 0.00 (4.0x row, -10% column)", f_note)
LV["check"] = f"LBO!$B${R}"
R += 2

# IRR sensitivity: premium x exit multiple (base debt path)
put(wsL, f"A{R}", "IRR: offer premium (down) x exit multiple vs entry (across), base leverage", f_bold); R += 1
prems = [0.30, 0.35, 0.40, 0.45, 0.50]
put(wsL, f"A{R}", "Premium \\ exit", f_bold)
for j, a_ in enumerate(adjs):
    put(wsL, f"{L(2 + j)}{R}", a_, f_in, PCT, fill_sub)
mtop = R
R += 1
for prem in prems:
    put(wsL, f"A{R}", prem, f_in, PCT, fill_sub)
    for j in range(5):
        c = L(2 + j)
        eqp = f"({NAMES['price']}*(1+$A{R})/100*{NAMES['dil']})"
        sp_eq0 = f"(({eqp}+{LV['nd0']})*(1+{NAMES['fees']})+{NAMES['min_cash']}-{BASE_D0})"
        sp_exit = f"(({LV['entry_mult']}*(1+{c}${mtop})*{BASE_X}-{BASE_D5}+{NAMES['min_cash']})*(1-{NAMES['mip']}))"
        put(wsL, f"{c}{R}", f"=IF({sp_exit}>0,({sp_exit}/{sp_eq0})^(1/5)-1,-1)", f_calc, PCT)
    R += 1
put(wsL, f"A{R}", "Note: the exit multiple is relative to the entry multiple at the BASE premium, so higher premiums "
                  "here are not rewarded with a higher exit multiple.", f_note)
R += 1
put(wsL, f"A{R}", "Not modelled: plc cost savings on delisting, add-on acquisitions, disposal of Fraud. These are "
                  "upside to a sponsor, and part of why real UK deals clear at ~11% in our simple model.", f_note)

# =======================================================================================
# Football field
# =======================================================================================
wsF = sheet("Football field", [46, 12, 12, 12, 50])
title(wsF, "Football field: value per share (pence)", "Each bar runs from the low to the high value of that method.")
header(wsF, 4, ["Method", "Low (p)", "High (p)", "Width", "Basis"])
FF = [
    ("52-week trading range", f"={NAMES['lo52']}", f"={NAMES['hi52']}", "LSEG"),
    ("Analyst target prices", f"={NAMES['tp_lo']}", f"={NAMES['tp_hi']}", "Low to high of 9 analysts (LSEG)"),
    ("Trading comps (EV/EBITDA FY27E)", f"={CI['Minimum']}", f"={CI['Median']}",
     "Core peers, minimum to median: GBG's growth is below the peer median"),
    ("Precedents (EV/FY1 EBITDA)", f"={PI[('mult', '25th percentile')]}", f"={PI[('mult', 'Median')]}",
     "UK software/data take-privates (EV/LTM EBITDA <= 30x), 25th percentile to median"),
    ("Precedent premiums", f"={PI[('prem', '25th percentile')]}", f"={PI[('prem', '75th percentile')]}",
     "Interquartile premium of the same deals, applied to 139.8p"),
    ("DCF", f"=MIN(DCF!B{sens_rows[0] + 1}:F{sens_rows[1] - 1})", f"=MAX(DCF!B{sens_rows[0] + 1}:F{sens_rows[1] - 1})",
     "WACC +/-1pt, terminal growth 1.5-3.5%"),
    ("LBO (sponsor IRR 25% to 15%)", f"=LBO!B{LV['p_irr_row']}", f"=LBO!F{LV['p_irr_row']}",
     "Max price a sponsor can pay; 4.0x debt, exit 10% below entry multiple, 10% MIP"),
    ("LBO downside (EBITDA +3% a year)", f"=LBO!B{LV['p_irr_down_row']}", f"=LBO!F{LV['p_irr_down_row']}",
     "Same, but EBITDA grows in line with FY27 guidance"),
    ("Trade buyer (DCF + share of synergies)",
     f"=DCF!D{sens_rows[0] + 3}+Summary!$B$30", f"=DCF!D{sens_rows[0] + 1}+Summary!$B$30",
     "DCF at base growth, WACC +/-1pt, plus half of capitalised synergies"),
]
for i, (lab, lo, hi, basis) in enumerate(FF):
    rr = 5 + i
    put(wsF, f"A{rr}", lab)
    put(wsF, f"B{rr}", lo, f_link, PENCE)
    put(wsF, f"C{rr}", hi, f_link, PENCE)
    put(wsF, f"D{rr}", f"=C{rr}-B{rr}", f_calc, PENCE)
    put(wsF, f"E{rr}", basis, f_note)
ff_last = 5 + len(FF) - 1
put(wsF, f"A{ff_last + 2}", "Current share price (p)")
put(wsF, f"B{ff_last + 2}", f"={NAMES['price']}", f_link, PENCE)
put(wsF, f"A{ff_last + 3}", "52-week high (p)")
put(wsF, f"B{ff_last + 3}", f"={NAMES['hi52']}", f_link, PENCE)
put(wsF, f"A{ff_last + 4}", "Recommended offer range: low (p)")  # = PE ability-to-pay
put(wsF, f"B{ff_last + 4}", "=Summary!B9", f_link, PENCE)
put(wsF, f"A{ff_last + 5}", "Recommended offer range: high (p)")
put(wsF, f"B{ff_last + 5}", "=Summary!B10", f_link, PENCE)

ch = BarChart()
ch.type, ch.grouping, ch.overlap = "bar", "stacked", 100
ch.title = "GB Group: value per share by method (pence)"
ch.y_axis.title = "Value per share (pence)"
ch.x_axis.title = None
cats = Reference(wsF, min_col=1, min_row=5, max_row=ff_last)
ch.add_data(Reference(wsF, min_col=2, min_row=4, max_row=ff_last), titles_from_data=True)
ch.add_data(Reference(wsF, min_col=4, min_row=4, max_row=ff_last), titles_from_data=True)
ch.set_categories(cats)
ch.series[0].graphicalProperties.noFill = True
ch.series[0].graphicalProperties.line.noFill = True
ch.series[1].graphicalProperties.solidFill = "1F3864"
ch.legend = None
ch.x_axis.scaling.orientation = "maxMin"
ch.y_axis.scaling.min = 100
ch.y_axis.majorGridlines = None
ch.height, ch.width = 9, 18
ch.roundedCorners = False
ch.x_axis.delete = False
ch.y_axis.delete = False
ch.title.overlay = False
wsF.add_chart(ch, f"A{ff_last + 8}")

# =======================================================================================
# Summary
# =======================================================================================
wsS = wb["Sheet"]
wsS.title = "Summary"
for i, w in enumerate([52, 14, 14, 60], 1):
    wsS.column_dimensions[L(i)].width = w
wsS.sheet_view.showGridLines = False
title(wsS, "GB Group plc (LSE: GBG): take-private valuation",
      f"Prepared by Taha Khan. Market data and consensus: LSEG Workspace, {DATA_DATE}. GBP millions; pence per share.")
put(wsS, "A4", "Thesis", f_bold)
put(wsS, "A5", "GBG (identity verification, fraud prevention and address data software) fell after cutting FY27 "
               "revenue growth guidance to 1-3% on attrition at a few large US customers. The rest of the group is "
               "growing and highly cash generative. A US private-equity firm (GTCR) explored a bid in 2022 when GBG "
               "was worth ~GBP 1.3bn; it is now worth ~GBP 320m.", f_note)
wsS.merge_cells("A5:D5")
wsS.row_dimensions[5].height = 54
wsS["A5"].alignment = Alignment(wrap_text=True, vertical="top")
put(wsS, "A7", "Private-equity ability-to-pay (offer range a sponsor could support)", f_bold)
header(wsS, 8, ["", "Per share (p)", "Premium", "Basis"])
put(wsS, "A9", "Low (sponsor earns 20% IRR)")
put(wsS, "B9", f"=ROUND(LBO!D{LV['p_irr_row']},0)", f_link, PENCE, fill_key)
put(wsS, "C9", f"=B9/{NAMES['price']}-1", f_calc, PCT)
put(wsS, "D9", "Max price at a 20% IRR: 4.0x debt, exit 10% below entry, 10% management equity (LBO sheet)", f_note)
put(wsS, "A10", "High (sponsor earns 15% IRR)")
put(wsS, "B10", f"=ROUND(LBO!F{LV['p_irr_row']},0)", f_link, PENCE, fill_key)
put(wsS, "C10", f"=B10/{NAMES['price']}-1", f_calc, PCT)
put(wsS, "D10", "Max price at a 15% IRR. Typical UK take-private premium is ~40% (197p): above this range", f_note)
put(wsS, "A11", "High end vs 52-week high")
put(wsS, "B11", f"=B10/{NAMES['hi52']}-1", f_calc, PCT)
put(wsS, "D11", "If negative, the board may argue the offer undervalues GBG (it traded higher this year)", f_note)
put(wsS, "A12", "Conclusion: at a normal ~40% premium a PE buyer earns ~13% on this conservative model, so a PE bid needs "
                "upside the model leaves out (cost savings, selling Fraud) or a lower premium. A trade buyer with "
                "synergies can pay more (football field).", f_note)
wsS.merge_cells("A12:D12")
wsS.row_dimensions[12].height = 40
wsS["A12"].alignment = Alignment(wrap_text=True, vertical="top")

put(wsS, "A13", "Key outputs", f_bold)
header(wsS, 14, ["", "Value", "", "Note"])
KO = [
    ("Share price (p)", f"={NAMES['price']}", PENCE, ""),
    ("Market cap", f"={NAMES['mcap']}", GBP, ""),
    ("Enterprise value", f"={NAMES['ev']}", GBP, ""),
    ("EV / FY27E EBITDA (GBG)", f"=Comps!K{gbg_row}", MULT, ""),
    ("EV / FY27E EBITDA (core peer median)", f"=Comps!K{STAT['Median']}", MULT, ""),
    ("DCF value per share (p)", f"={V['pps']}", PENCE, "Base WACC and terminal growth"),
    ("WACC", f"={NAMES['wacc']}", PCT, ""),
    ("Terminal growth implied by today's price", f"={V['implied_g']}", PCT, "What the market is pricing in"),
    ("LBO IRR at base premium (40%)", f"={LV['irr']}", PCT, "4.0x debt at 10%, exit 10% below entry, 10% MIP"),
    ("LBO IRR, downside case", f"={LV['irr_down']}", PCT, "EBITDA +3% a year instead of consensus"),
    ("LBO money multiple", f"={LV['mom']}", MULT, ""),
    ("Max sponsor price at 20% IRR (p)", f"={LV['pmax_h']}", PENCE, ""),
    ("Precedent median EV / FY1 EBITDA", f"=Precedents!P{PS['Median']}", MULT, "Deals with EV/LTM EBITDA <= 30x"),
    ("Precedent median premium", f"=Precedents!N{PS['Median']}", PCT, ""),
]
for i, (lab, f, fmt, note) in enumerate(KO):
    rr = 15 + i
    put(wsS, f"A{rr}", lab)
    put(wsS, f"B{rr}", f, f_link, fmt)
    put(wsS, f"D{rr}", note, f_note)
# synergy helper (used by the football field)
put(wsS, "A29", "Trade-buyer synergies (helper)", f_bold)
put(wsS, "A30", "Value per share of the synergies paid to GBG shareholders (p)")
put(wsS, "B30", f"=({I(CONS['revenue'], 'B')}-{I(CONS['ebitda'], 'B')})*{NAMES['syn']}*(1-{NAMES['tax']})"
                f"/({NAMES['wacc']}-{NAMES['g']})*{NAMES['syn_share']}/{NAMES['shares']}*100", f_calc, PENCE)
put(wsS, "D30", "= cost base x synergy % x (1 - tax) / (WACC - g) x share paid away / shares", f_note)
put(wsS, "A32", "Colour code: blue = input, black = formula, green = link to another sheet, yellow = key output "
                "or assumption.", f_note)
put(wsS, "A33", "Not investment advice. Student project; LSEG data used under a UCL academic licence and not "
                "for redistribution.", f_note)

# =======================================================================================
# Screen (values from scripts 12 and 14)
# =======================================================================================
wsX = sheet("Screen", [44, 12, 12, 12, 12, 12, 12, 12, 12])
title(wsX, "How GBG was chosen", "Values copied from outputs/backtest_summary.csv and outputs/shortlist_lbo.csv.")
bt = pd.read_csv(OUT / "backtest_summary.csv")
bt = bt[(bt.snapshot.astype(str) == "Pooled") & bt["sample"].str.startswith("All-Share")]
header(wsX, 4, ["Backtest (All-Share, 2023-26 pooled)", "Outcome", "Targets", "In top fifth", "By chance",
                "AUC", "p-value"])
R = 5
for x in bt.itertuples():
    put(wsX, f"A{R}", x.rule)
    put(wsX, f"B{R}", x.outcome)
    put(wsX, f"C{R}", int(x.targets), f_in, '0')
    put(wsX, f"D{R}", int(x.targets_in_top_fifth), f_in, '0')
    put(wsX, f"E{R}", float(x.expected_by_chance), f_in, '0.0')
    put(wsX, f"F{R}", float(x.auc), f_in, '0.00')
    put(wsX, f"G{R}", float(x.perm_p_value), f_in, '0.00')
    R += 1
R += 1
sl = pd.read_csv(OUT / "shortlist_lbo.csv").head(15)
header(wsX, R, ["Shortlist (top 15 by simplified-LBO IRR)", "Mkt cap", "Net debt/EBITDA", "Growth", "Cash conv.",
                "IRR (base)", "IRR (cons.)", "Free float %"])
R += 1
for x in sl.itertuples():
    put(wsX, f"A{R}", x.name)
    put(wsX, f"B{R}", x.mcap_gbp / 1e6, f_in, GBP0)
    put(wsX, f"C{R}", x.nd_ebitda, f_in, MULT)
    put(wsX, f"D{R}", x.growth, f_in, PCT)
    put(wsX, f"E{R}", x.conversion, f_in, PCT)
    put(wsX, f"F{R}", x.irr, f_in, PCT)
    put(wsX, f"G{R}", x.irr_conservative, f_in, PCT)
    put(wsX, f"H{R}", x.free_float / 100 if x.free_float == x.free_float else None, f_in, PCT)
    R += 1
put(wsX, f"A{R + 1}", "Excluded on judgement: oil & gas (depleting assets), majority-controlled companies (free float "
                      "< 50%), construction contractors, airlines. GBG chosen: recurring software revenue, low debt, "
                      "99% free float, prior PE interest.", f_note)

for ws in wb.worksheets:
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
order = ["Summary", "Inputs", "Comps", "Precedents", "DCF", "LBO", "Football field", "Screen"]
wb._sheets = [wb[n] for n in order]
out = OUT / "GBG_valuation.xlsx"
wb.save(out)
print("saved", out)
