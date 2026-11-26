"""
Step 3 - Download daily share prices and share counts from Yahoo Finance (yfinance).

Ticker list = every ticker that appeared in any Wikipedia FTSE 100/250 snapshot
            + every London equity ticker linked to a filing company (from step 1)
            + data/manual_tickers.csv if it exists (one column "yahoo", for hand-added tickers)
            + index and FX series used later (FTSE All-Share, FTSE 100, FTSE 250, GBP/USD, GBP/EUR).

London tickers on Yahoo end in ".L" and a dot/slash inside becomes a dash: BT.A -> BT-A.L.
Prices on .L tickers are usually in pence ("GBp"); the currency is recorded in the log.

Expect many delisted takeover targets to return no data - that gap is exactly what the
coverage audit measures, so failures are logged, not fatal.

Outputs (in data/raw/):
  prices/<TICKER>.csv     Date, Open, High, Low, Close, Adj Close, Volume, Dividends, Stock Splits
  shares/<TICKER>.csv     date, shares_outstanding (Yahoo's share-count history, where available)
  prices_log.csv          ticker, source, rows, first_date, last_date, currency, shares_rows, error

Run time: roughly 20-40 minutes. Safe to re-run (finished tickers are skipped).
"""

import re
import time

import pandas as pd
import yfinance as yf

from common import DATA, RAW, log

START = "2021-01-01"
PRICE_DIR, SHARE_DIR = RAW / "prices", RAW / "shares"
PRICE_DIR.mkdir(exist_ok=True)
SHARE_DIR.mkdir(exist_ok=True)
EXTRA = ["^FTAS", "^FTSE", "^FTMC", "GBPUSD=X", "GBPEUR=X"]


def to_yahoo(t: str) -> str:
    t = re.sub(r"\[.*?\]", "", str(t))          # drop Wikipedia footnote marks like [1]
    t = re.sub(r"^(LSE|LON)\s*:\s*", "", t.strip(), flags=re.I)
    t = t.strip().upper().rstrip("./")
    t = re.sub(r"[./ ]+", "-", t)
    return f"{t}.L"


def ticker_list() -> pd.DataFrame:
    rows = []
    w = pd.read_csv(RAW / "wiki_constituents.csv", dtype=str)
    rows += [(to_yahoo(t), "wikipedia") for t in w.ticker_raw.dropna().unique()]
    f = pd.read_csv(RAW / "isin_figi.csv", dtype=str)
    f = f[(f.marketSector == "Equity") & (f.exchCode == "LN") & f.ticker.notna()]
    rows += [(to_yahoo(t), "filings") for t in f.ticker.unique()]
    manual = DATA / "manual_tickers.csv"
    if manual.exists():
        rows += [(t, "manual") for t in pd.read_csv(manual, dtype=str).yahoo.dropna()]
    rows += [(t, "index_fx") for t in EXTRA]
    df = pd.DataFrame(rows, columns=["ticker", "source"])
    return df.groupby("ticker", as_index=False).source.agg(lambda s: "+".join(sorted(set(s))))


def safe_name(t: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", t)


def main():
    tickers = ticker_list()
    log_path = RAW / "prices_log.csv"
    prev = pd.read_csv(log_path, dtype=str) if log_path.exists() else pd.DataFrame(columns=["ticker"])
    done = set(prev.ticker)
    todo = tickers[~tickers.ticker.isin(done)]
    log(f"{len(tickers)} tickers; {len(done)} already attempted; {len(todo)} to download")

    rows = []
    for n, (tic, src) in enumerate(todo.itertuples(index=False), 1):
        rec = {"ticker": tic, "source": src, "rows": 0, "first_date": "", "last_date": "",
               "currency": "", "shares_rows": 0, "error": ""}
        try:
            tk = yf.Ticker(tic)
            h = tk.history(start=START, auto_adjust=False, actions=True)
            if h is not None and len(h):
                h.index = h.index.tz_localize(None) if h.index.tz is not None else h.index
                h.to_csv(PRICE_DIR / f"{safe_name(tic)}.csv", index_label="Date")
                rec.update(rows=len(h), first_date=str(h.index.min().date()), last_date=str(h.index.max().date()))
                rec["currency"] = (tk.history_metadata or {}).get("currency", "")
                try:
                    sh = tk.get_shares_full(start=START)
                    if sh is not None and len(sh):
                        ix = pd.to_datetime(sh.index)
                        sh.index = ix.tz_localize(None) if ix.tz is not None else ix
                        sh.rename("shares_outstanding").to_csv(SHARE_DIR / f"{safe_name(tic)}.csv", index_label="date")
                        rec["shares_rows"] = len(sh)
                except Exception as e:
                    rec["error"] = f"shares: {e}"[:150]
            else:
                rec["error"] = "no price data"
        except Exception as e:
            rec["error"] = str(e)[:150]
        rows.append(rec)
        if n % 25 == 0 or n == len(todo):
            pd.concat([prev, pd.DataFrame(rows)]).to_csv(log_path, index=False)
            got = sum(r["rows"] > 0 for r in rows)
            log(f"{n}/{len(todo)} attempted, {got} with prices")
        time.sleep(0.4)

    final = pd.read_csv(log_path, dtype=str)
    ok = (final.rows.astype(float) > 0).sum()
    log(f"DONE. {ok} of {len(final)} tickers returned prices. Missing ones are listed in prices_log.csv")
    log("Send back the whole data\\raw folder (or leave it in the connected folder).")


if __name__ == "__main__":
    main()
