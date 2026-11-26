"""
Step 10 - Combine the LSEG price files into one compressed file (no LSEG connection needed).

Reads  data/raw/lseg/prices/*.csv
Writes data/raw/lseg/lseg_prices_all.csv.gz  (columns: ric, date, close_gbp, mcap_gbp)
Files without prices (bonds, funds, list codes) are skipped and counted.
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
LSEG = ROOT / "data" / "raw" / "lseg"

frames, skipped = [], 0
for f in sorted((LSEG / "prices").glob("*.csv")):
    df = pd.read_csv(f)
    if "Price Close" not in df.columns or df.empty:
        skipped += 1
        continue
    out = pd.DataFrame({
        "ric": df["Instrument"],
        "date": pd.to_datetime(df["Date"], errors="coerce").dt.date,
        "close_gbp": pd.to_numeric(df["Price Close"], errors="coerce"),
        "mcap_gbp": pd.to_numeric(df.get("Company Market Cap"), errors="coerce"),
    }).dropna(subset=["date", "close_gbp"])
    frames.append(out)

allp = pd.concat(frames, ignore_index=True)
path = LSEG / "lseg_prices_all.csv.gz"
allp.to_csv(path, index=False, compression="gzip")
print(f"Packed {allp.ric.nunique()} companies, {len(allp):,} rows -> {path.name} "
      f"({path.stat().st_size / 1e6:.1f} MB); skipped {skipped} files with no prices")
