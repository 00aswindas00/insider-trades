"""Fetch insider-trading / SAST disclosures from BSE.

BSE exposes these as corporate announcements under the category
"Insider Trading / SAST". The pattern (verified): warm cookies on bseindia.com,
then call the api host with a Referer header. Response is paginated (50/page);
Table1[0].ROWCNT gives the total for the window.

NOTE: the JSON gives the event + company + PDF link, not the numeric transaction
fields (those are inside the PDF attachment). Rows are stored with blank
qty/value; `filing_url` points to the PDF for manual/future extraction.

Usage:
    python ingest_bse.py                 # last 7 days
    python ingest_bse.py --days 30
    python ingest_bse.py --max-pages 20  # safety cap
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date, timedelta

import requests

import config


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update(config.BSE_HEADERS)
    s.get(config.BSE_BASE, timeout=30)   # warm cookies
    return s


def fetch_insider(days: int = 7, max_pages: int = 50, archive: bool = True,
                  progress: bool = True) -> list[dict]:
    """Return raw BSE announcement records for the Insider Trading / SAST category."""
    s = _session()
    to_d = date.today()
    frm = to_d - timedelta(days=days)
    base_params = {
        "strCat": config.BSE_INSIDER_CATEGORY,
        "strPrevDate": frm.strftime("%Y%m%d"),
        "strToDate": to_d.strftime("%Y%m%d"),
        "strScrip": "",
        "strSearch": "P",
        "strType": "C",
        "subcategory": "-1",
    }

    records: list[dict] = []
    total = None
    for page in range(1, max_pages + 1):
        params = dict(base_params, pageno=page)
        # Resilient per-page fetch: retry transient network errors, then stop
        # gracefully and return what we have (don't crash the whole run).
        j = None
        for attempt in range(3):
            try:
                r = s.get(config.BSE_ANN_API, params=params, timeout=30)
                r.raise_for_status()
                j = r.json()
                break
            except requests.RequestException as e:
                if attempt == 2:
                    if progress:
                        print(f"  BSE page {page}: network error after retries ({e}); "
                              f"stopping with {len(records)} row(s)", flush=True)
                    return records
                time.sleep(1.0 * (attempt + 1))
        if j is None:
            break
        rows = j.get("Table", []) or []
        if total is None:
            total = (j.get("Table1") or [{}])[0].get("ROWCNT", 0)
        if not rows:
            break
        records.extend(rows)
        if progress:
            print(f"  BSE page {page}: +{len(rows)} -> {len(records)}/{total}", flush=True)
        if len(records) >= (total or 0):
            break
        time.sleep(0.5)  # be polite

    if archive and records:
        stamp = to_d.strftime("%Y%m%d")
        (config.RAW_DIR / f"bse_insider_{stamp}.json").write_text(
            json.dumps(records, indent=2), encoding="utf-8")
    return records


def _main() -> None:
    ap = argparse.ArgumentParser(description="Fetch BSE insider-trading / SAST disclosures")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--max-pages", type=int, default=50)
    args = ap.parse_args()

    data = fetch_insider(days=args.days, max_pages=args.max_pages)
    print(f"fetched {len(data)} BSE record(s)")
    if not data:
        print("No records for this window.")
        return

    import normalize
    import storage
    df = normalize.bse_to_dataframe(data)
    merged = storage.upsert(df)
    print(f"stored -> {config.CSV_FILE}  (total rows: {len(merged)})")


if __name__ == "__main__":
    _main()
