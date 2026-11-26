"""
Step 1 - Build the raw inputs for the point-in-time screening universe.

What it downloads (all free, no API key needed):
  A. FTSE 100 and FTSE 250 constituent tables as Wikipedia showed them on 1 January
     of 2023, 2024, 2025 and 2026, plus today (uses the page revision history).
  B. The index of every GB filing on filings.xbrl.org (company LEI, name, year-end, file link).
  C. For each filing company: its ISINs (GLEIF), then the London ticker for each
     equity ISIN (OpenFIGI). This links "company in the filings" -> "Yahoo ticker".

Outputs (in data/raw/):
  wiki_constituents.csv      snapshot_date, index, revid, rev_timestamp, company, ticker_raw, + other columns
  wiki_html/                 the raw page HTML for each snapshot (audit trail)
  filings_index.csv          filing_id, lei, entity_name, period_end, date_added, json_url, ...
  lei_isins.csv              lei, isin
  isin_figi.csv              isin, ticker, exchCode, name, securityType, securityType2, marketSector

Run time: roughly 30-40 minutes (GLEIF and OpenFIGI are rate-limited).
Safe to re-run: finished parts are cached and skipped.
"""

import io
import json
import os
import time

import pandas as pd

from common import RAW, make_session, log

S = make_session()

SNAPSHOTS = ["2023-01-01", "2024-01-01", "2025-01-01", "2026-01-01", "now"]
WIKI_PAGES = {"FTSE 100": "FTSE 100 Index", "FTSE 250": "FTSE 250 Index"}
WIKI_API = "https://en.wikipedia.org/w/api.php"


# --------------------------------------------------------------------------------------
# A. Wikipedia constituent snapshots
# --------------------------------------------------------------------------------------
def revision_before(title: str, when: str) -> dict:
    """Latest revision of `title` made before `when` (ISO date) - or the current one."""
    params = {
        "action": "query", "prop": "revisions", "titles": title, "rvlimit": 1,
        "rvprop": "ids|timestamp", "format": "json", "formatversion": 2,
    }
    if when != "now":
        params.update({"rvstart": f"{when}T00:00:00Z", "rvdir": "older"})
    r = S.get(WIKI_API, params=params, timeout=30)
    r.raise_for_status()
    rev = r.json()["query"]["pages"][0]["revisions"][0]
    return {"revid": rev["revid"], "timestamp": rev["timestamp"]}


def revision_html(revid: int) -> str:
    params = {"action": "parse", "oldid": revid, "prop": "text", "format": "json", "formatversion": 2}
    r = S.get(WIKI_API, params=params, timeout=60)
    r.raise_for_status()
    return r.json()["parse"]["text"]


def constituent_table(html: str) -> pd.DataFrame:
    """Pick the table that looks like the constituent list (has a Ticker/EPIC column, >= 50 rows)."""
    best = None
    for t in pd.read_html(io.StringIO(html)):
        t.columns = [" ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in t.columns]
        tick_cols = [c for c in t.columns if any(k in c.lower() for k in ("ticker", "epic", "symbol"))]
        if tick_cols and len(t) >= 50 and (best is None or len(t) > len(best[0])):
            best = (t, tick_cols[0])
    if best is None:
        raise ValueError("no constituent table found")
    t, tick_col = best
    comp_col = next((c for c in t.columns if "company" in c.lower() or "name" in c.lower()), t.columns[0])
    t = t.rename(columns={tick_col: "ticker_raw", comp_col: "company"})
    return t


def wikipedia_snapshots() -> None:
    out = RAW / "wiki_constituents.csv"
    if out.exists():
        log(f"[A] {out.name} exists - skipping")
        return
    html_dir = RAW / "wiki_html"
    html_dir.mkdir(exist_ok=True)
    frames, report = [], []
    for index, title in WIKI_PAGES.items():
        for snap in SNAPSHOTS:
            rev = revision_before(title, snap)
            html = revision_html(rev["revid"])
            (html_dir / f"{index.replace(' ', '')}_{snap}_{rev['revid']}.html").write_text(html, encoding="utf-8")
            try:
                t = constituent_table(html)
            except ValueError:
                log(f"[A] WARNING {index} {snap}: no table found in revision {rev['revid']}")
                report.append((index, snap, rev["revid"], 0))
                continue
            t.insert(0, "rev_timestamp", rev["timestamp"])
            t.insert(0, "revid", rev["revid"])
            t.insert(0, "index", index)
            t.insert(0, "snapshot_date", snap)
            frames.append(t)
            report.append((index, snap, rev["revid"], len(t)))
            log(f"[A] {index} as at {snap}: revision {rev['revid']} ({rev['timestamp']}), {len(t)} rows")
            time.sleep(1)
    pd.concat(frames, ignore_index=True).to_csv(out, index=False)
    log("[A] Row counts (expect ~100 for FTSE 100 and ~250 for FTSE 250):")
    for r in report:
        log(f"      {r[0]:9s} {r[1]:10s} rev {r[2]}: {r[3]} rows")


# --------------------------------------------------------------------------------------
# B. filings.xbrl.org index of GB filings
# --------------------------------------------------------------------------------------
def filings_index() -> pd.DataFrame:
    out = RAW / "filings_index.csv"
    if out.exists():
        log(f"[B] {out.name} exists - skipping")
        return pd.read_csv(out)
    url = "https://filings.xbrl.org/api/filings"
    params = {"filter[country]": "GB", "include": "entity", "page[size]": 100}
    rows, page = [], 0
    while url:
        r = S.get(url, params=params, timeout=60)
        r.raise_for_status()
        j = r.json()
        ents = {e["id"]: e["attributes"] for e in j.get("included", []) if e["type"] == "entity"}
        for f in j["data"]:
            a = f["attributes"]
            ent_id = f["relationships"]["entity"]["data"]["id"]
            ent = ents.get(ent_id, {})
            rows.append({
                "filing_id": f["id"], "lei": ent.get("identifier"), "entity_name": ent.get("name"),
                "period_end": a.get("period_end"), "date_added": a.get("date_added"),
                "fxo_id": a.get("fxo_id"), "json_url": a.get("json_url"),
                "error_count": a.get("error_count"), "warning_count": a.get("warning_count"),
            })
        page += 1
        url, params = j["links"].get("next"), None      # "next" already carries the query string
        log(f"[B] page {page}: {len(rows)} filings so far (of {j['meta']['count']})")
        time.sleep(0.5)
    df = pd.DataFrame(rows)
    df.to_csv(out, index=False)
    log(f"[B] saved {len(df)} filings for {df.lei.nunique()} companies")
    return df


# --------------------------------------------------------------------------------------
# C1. GLEIF: LEI -> ISINs
# --------------------------------------------------------------------------------------
def lei_isins(leis) -> pd.DataFrame:
    out = RAW / "lei_isins.csv"
    done = pd.read_csv(out, dtype=str) if out.exists() else pd.DataFrame(columns=["lei", "isin"])
    seen = set(done.lei)
    todo = [l for l in leis if l not in seen]
    log(f"[C1] GLEIF: {len(seen)} LEIs cached, {len(todo)} to fetch (~1 s each)")
    buffer = []
    for i, lei in enumerate(todo, 1):
        isins, url = [], f"https://api.gleif.org/api/v1/lei-records/{lei}/isins"
        params = {"page[size]": 200}
        pages = 0
        while url and pages < 5:      # banks list 10,000s of note ISINs; shares are never that far down
            pages += 1
            r = S.get(url, params=params, timeout=30)
            if r.status_code == 404:
                break
            r.raise_for_status()
            j = r.json()
            isins += [d["attributes"]["isin"] for d in j.get("data", [])]
            url, params = j.get("links", {}).get("next"), None
            time.sleep(1.05)                              # GLEIF limit: 60 requests/minute
        buffer += [{"lei": lei, "isin": x} for x in isins] or [{"lei": lei, "isin": ""}]
        if i % 50 == 0 or i == len(todo):
            pd.concat([done, pd.DataFrame(buffer)]).to_csv(out, index=False)
            log(f"[C1] {i}/{len(todo)} LEIs done")
    return pd.read_csv(out, dtype=str).fillna("")


# --------------------------------------------------------------------------------------
# C2. OpenFIGI: ISIN -> London ticker
# --------------------------------------------------------------------------------------
def choose_isins(li: pd.DataFrame) -> list:
    """Drop obvious bonds. Eurobonds start 'XS'. Heavy issuers (banks) list hundreds of notes:
    for those keep only GB00 ISINs, which is where UK ordinary shares sit."""
    li = li[(li["isin"] != "") & (~li["isin"].str.startswith("XS"))]
    keep = []
    for lei, g in li.groupby("lei"):
        isins = g["isin"].tolist()
        if len(isins) > 100:
            isins = [x for x in isins if x.startswith("GB00")][:100]
        keep += isins
    return sorted(set(keep))


def isin_figi(isins) -> pd.DataFrame:
    out = RAW / "isin_figi.csv"
    done = pd.read_csv(out, dtype=str) if out.exists() else pd.DataFrame(columns=["isin"])
    seen = set(done["isin"])
    todo = [x for x in isins if x not in seen]
    key = os.environ.get("OPENFIGI_API_KEY")               # optional; makes it ~10x faster
    batch, pause = (100, 0.3) if key else (10, 2.6)        # free: 10 jobs/request, 25 requests/min
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-OPENFIGI-APIKEY"] = key
    log(f"[C2] OpenFIGI: {len(todo)} ISINs to map in batches of {batch}")
    rows = []
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        jobs = [{"idType": "ID_ISIN", "idValue": x, "exchCode": "LN"} for x in chunk]
        r = S.post("https://api.openfigi.com/v3/mapping", data=json.dumps(jobs), headers=headers, timeout=60)
        if r.status_code == 429:
            log("[C2] rate limited - waiting 60 s")
            time.sleep(60)
            r = S.post("https://api.openfigi.com/v3/mapping", data=json.dumps(jobs), headers=headers, timeout=60)
        r.raise_for_status()
        for isin, res in zip(chunk, r.json()):
            hits = res.get("data", [])
            if not hits:
                rows.append({"isin": isin})
            for h in hits:
                rows.append({"isin": isin, **{k: h.get(k) for k in
                             ("ticker", "exchCode", "name", "securityType", "securityType2",
                              "marketSector", "figi", "compositeFIGI")}})
        if (i // batch) % 20 == 0 or i + batch >= len(todo):
            pd.concat([done, pd.DataFrame(rows)]).to_csv(out, index=False)
            log(f"[C2] {min(i + batch, len(todo))}/{len(todo)} ISINs done")
        time.sleep(pause)
    pd.concat([done, pd.DataFrame(rows)]).to_csv(out, index=False)
    return pd.read_csv(out, dtype=str)


if __name__ == "__main__":
    wikipedia_snapshots()
    fi = filings_index()
    li = lei_isins(sorted(fi.lei.dropna().unique()))
    fg = isin_figi(choose_isins(li))
    eq = fg[(fg["marketSector"] == "Equity") & fg["ticker"].notna()]
    log(f"DONE. {fi.lei.nunique()} filing companies; {eq["isin"].nunique()} ISINs mapped to London equity tickers.")
    log("Next: python scripts\\02_financials.py")
