"""
Step 6 - Download each company's sector and industry from Yahoo Finance.

Why: Wikipedia's sector labels are inconsistent between page versions and sometimes wrong
(e.g. a software reseller listed under Aerospace & Defence). Yahoo uses one consistent scheme:
  sector   - 11 broad groups (used for sector-relative valuation: enough peers in each)
  industry - ~150 narrow groups (used for the 'peer was bid for last year' trait)

Output: data/raw/yahoo_sectors.csv   ticker, sector, industry, long_name, quote_type, currency
Run time: ~10-15 minutes. Safe to re-run (finished tickers are skipped).
"""

import time

import pandas as pd
import yfinance as yf

from common import RAW, log

out = RAW / "yahoo_sectors.csv"
tickers = pd.read_csv(RAW / "prices_log.csv", dtype=str)
tickers = tickers[(tickers.rows.astype(float) > 0) & tickers.ticker.str.endswith(".L")].ticker.tolist()
done = pd.read_csv(out, dtype=str) if out.exists() else pd.DataFrame(columns=["ticker"])
todo = [t for t in tickers if t not in set(done.ticker)]
log(f"{len(tickers)} tickers with prices; {len(todo)} to look up")

rows = []
for n, t in enumerate(todo, 1):
    try:
        info = yf.Ticker(t).info or {}
        rows.append({"ticker": t, "sector": info.get("sector"), "industry": info.get("industry"),
                     "long_name": info.get("longName"), "quote_type": info.get("quoteType"),
                     "currency": info.get("currency")})
    except Exception as e:
        rows.append({"ticker": t, "error": str(e)[:120]})
    if n % 25 == 0 or n == len(todo):
        pd.concat([done, pd.DataFrame(rows)]).to_csv(out, index=False)
        log(f"{n}/{len(todo)} done")
    time.sleep(0.5)

final = pd.read_csv(out, dtype=str)
log(f"DONE. {final.sector.notna().sum()} of {len(final)} tickers have a sector.")
