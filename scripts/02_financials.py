"""
Step 2 - Download the IFRS financial facts from every GB filing on filings.xbrl.org.

For each filing in data/raw/filings_index.csv (made by step 1) it downloads the xBRL-JSON
file and keeps every *numeric* IFRS fact that has no extra breakdown (no segment or equity-
component axis). That covers the face of the income statement, balance sheet and cash-flow
statement: revenue, operating profit, D&A, cash, borrowings, leases, equity, operating cash
flow, capex, interest paid, EPS and so on. Processing into traits is done afterwards.

Output:
  data/raw/xbrl_facts/<filing_id>.csv    one small file per filing (lets the script resume)
  data/raw/xbrl_facts_all.csv.gz         all facts combined (send this file back)
  data/raw/xbrl_download_log.csv         status of every filing (ok / error message)

Columns: filing_id, lei, concept, period_raw, start_date, end_date, is_instant, value, unit, decimals

Dates: xBRL-JSON writes "end of 31 July 2022" as 2022-08-01T00:00:00, so we subtract one day
to get the true balance-sheet / year-end date.

Run time: roughly 30-60 minutes for ~3,000 filings. Safe to re-run (finished filings are skipped).
"""

import datetime as dt
import gzip
import time

import pandas as pd

from common import RAW, make_session, log

BASE = "https://filings.xbrl.org"
FACT_DIR = RAW / "xbrl_facts"
FACT_DIR.mkdir(exist_ok=True)
ALLOWED_DIMS = {"concept", "entity", "period", "unit", "language"}

S = make_session()


def to_date(s: str) -> str:
    """'2022-08-01T00:00:00' -> '2022-07-31' (end-of-day convention); '2022-08-01' stays."""
    if "T" in s:
        d, t = s.split("T")
        day = dt.date.fromisoformat(d)
        if t.startswith("00:00:00"):
            day -= dt.timedelta(days=1)
        return day.isoformat()
    return s


def parse_facts(j: dict, filing_id, lei) -> list:
    rows = []
    for f in j.get("facts", {}).values():
        dims = f.get("dimensions", {})
        concept = dims.get("concept", "")
        if not concept.startswith("ifrs-full:") or set(dims) - ALLOWED_DIMS:
            continue                                  # skip company-specific tags and broken-down facts
        try:
            value = float(f.get("value"))
        except (TypeError, ValueError):
            continue                                  # skip text facts
        period = dims.get("period", "")
        if "/" in period:
            start, end = period.split("/")
            start_date, end_date, inst = start[:10], to_date(end), False
        else:
            start_date, end_date, inst = "", to_date(period), True
        rows.append({
            "filing_id": filing_id, "lei": lei, "concept": concept.split(":", 1)[1],
            "period_raw": period, "start_date": start_date, "end_date": end_date,
            "is_instant": inst, "value": value, "unit": dims.get("unit", ""),
            "decimals": f.get("decimals"),
        })
    return rows


def main():
    idx = pd.read_csv(RAW / "filings_index.csv", dtype=str)
    log_path = RAW / "xbrl_download_log.csv"
    status = pd.read_csv(log_path, dtype=str) if log_path.exists() else pd.DataFrame(columns=["filing_id", "status"])
    ok = set(status.loc[status.status == "ok", "filing_id"])
    todo = idx[~idx.filing_id.isin(ok)]
    log(f"{len(idx)} filings in index; {len(ok)} already done; {len(todo)} to download")

    new_status = []
    for n, row in enumerate(todo.itertuples(), 1):
        try:
            if not isinstance(row.json_url, str) or not row.json_url:
                raise ValueError("no json_url")
            r = S.get(BASE + row.json_url, timeout=120)
            r.raise_for_status()
            facts = parse_facts(r.json(), row.filing_id, row.lei)
            pd.DataFrame(facts).to_csv(FACT_DIR / f"{row.filing_id}.csv", index=False)
            new_status.append({"filing_id": row.filing_id, "status": "ok", "n_facts": len(facts)})
        except Exception as e:                        # log and carry on; re-running retries failures
            new_status.append({"filing_id": row.filing_id, "status": f"error: {e}"[:200], "n_facts": 0})
        if n % 50 == 0 or n == len(todo):
            status = pd.concat([status[status.filing_id.isin(ok)], pd.DataFrame(new_status)])
            status.drop_duplicates("filing_id", keep="last").to_csv(log_path, index=False)
            n_err = sum(s["status"] != "ok" for s in new_status)
            log(f"{n}/{len(todo)} downloaded ({n_err} errors so far)")
        time.sleep(0.3)                               # be polite to a free service

    # Combine every per-filing file into one compressed file to send back
    files = sorted(FACT_DIR.glob("*.csv"))
    out = RAW / "xbrl_facts_all.csv.gz"
    with gzip.open(out, "wt", encoding="utf-8", newline="") as gz:
        header_done = False
        for f in files:
            try:
                d = pd.read_csv(f)
            except pd.errors.EmptyDataError:
                continue
            d.to_csv(gz, index=False, header=not header_done)
            header_done = True
    final = pd.read_csv(log_path, dtype=str)
    log(f"DONE. {(final.status == 'ok').sum()} filings OK, {(final.status != 'ok').sum()} errors.")
    log(f"Combined file: {out}  ({out.stat().st_size / 1e6:.1f} MB)")
    log("If there are errors, simply run this script again - it only retries the failures.")
    log("Next: python scripts\\03_prices.py")


if __name__ == "__main__":
    main()
