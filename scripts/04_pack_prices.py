"""
Step 4 - Pack the ~650 per-ticker price and share-count files into two compressed files,
so they can be read in one go (and so the raw folders can be ignored by Git).

Outputs (in data/raw/):
  prices_all.csv.gz   ticker, Date, Open, High, Low, Close, Adj Close, Volume, Dividends, Stock Splits
  shares_all.csv.gz   ticker, date, shares_outstanding

Run time: under a minute.
"""

import pandas as pd

from common import RAW, log


def pack(folder: str, out_name: str) -> None:
    frames = []
    for f in sorted((RAW / folder).glob("*.csv")):
        try:
            d = pd.read_csv(f)
        except pd.errors.EmptyDataError:
            continue
        if len(d):
            d.insert(0, "ticker", f.stem)
            frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    out = RAW / out_name
    df.to_csv(out, index=False, compression="gzip")
    log(f"{out_name}: {df.ticker.nunique()} tickers, {len(df):,} rows, {out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    pack("prices", "prices_all.csv.gz")
    pack("shares", "shares_all.csv.gz")
    log("DONE.")
