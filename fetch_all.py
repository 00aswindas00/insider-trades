"""Fetch live insider data from all authorized exchange sources and store it.

Sources (authorized institutions):
  - NSE  : /api/corporates-pit  (structured per-transaction PIT disclosures)
  - BSE  : corporate announcements, category "Insider Trading / SAST"

SEBI is the *regulator* (it defines the disclosure rules) and does not publish a
clean per-transaction feed, so the transaction data comes from the two exchanges
where companies actually file.

Each source is best-effort: if one fails or is blocked (NSE commonly returns 0
rows from non-Indian / datacenter IPs), the others still load. Per-source health
is recorded to data/source_status.json so the web app can show a fallback link
to the official site page when a source errors or returns nothing.

Usage:
    python fetch_all.py                 # last 7 days, both exchanges
    python fetch_all.py --days 30
    python fetch_all.py --refresh-master  # also refresh BSE scrip<->ISIN master
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime

import pandas as pd

import config
import normalize
import storage


def _status_entry(name: str, status: str, count: int = 0, error: str | None = None) -> dict:
    page = config.SOURCE_PAGES.get(name, {})
    return {
        "source": name,
        "status": status,                 # "ok" | "empty" | "error"
        "count": count,
        "error": error,
        "label": page.get("label", name),
        "url": page.get("url"),
        "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def _write_status(sources: dict) -> None:
    try:
        config.STATUS_FILE.write_text(json.dumps(sources, indent=2), encoding="utf-8")
    except Exception:
        pass


def fetch_all(days: int = 7, refresh_master: bool = False) -> dict:
    if refresh_master:
        try:
            import securities
            securities.refresh_master()
            print("BSE security master refreshed.")
        except Exception as e:
            print(f"  ! could not refresh BSE master: {e}")

    frames: list[pd.DataFrame] = []
    sources: dict[str, dict] = {}

    # --- NSE ---
    try:
        import ingest_nse
        nse_raw = ingest_nse.fetch_pit(days=days)
        if nse_raw:
            frames.append(normalize.to_dataframe(nse_raw, exchange="NSE"))
            sources["NSE"] = _status_entry("NSE", "ok", count=len(nse_raw))
        else:
            # 200 but no rows -> usually an IP soft-block from datacenter/non-Indian IPs
            sources["NSE"] = _status_entry("NSE", "empty", count=0)
        print(f"NSE : {len(nse_raw)} record(s)")
        if not nse_raw:
            print("      (0 from this IP is expected - NSE soft-blocks datacenter/"
                  "non-Indian IPs; open the NSE page link in the app)")
    except Exception as e:
        sources["NSE"] = _status_entry("NSE", "error", error=str(e))
        print(f"NSE : ERROR {e}")
    _write_status(sources)  # persist early so NSE status survives a later failure

    # --- BSE ---
    try:
        import ingest_bse
        bse_raw = ingest_bse.fetch_insider(days=days)
        if bse_raw:
            frames.append(normalize.bse_to_dataframe(bse_raw))
            sources["BSE"] = _status_entry("BSE", "ok", count=len(bse_raw))
        else:
            sources["BSE"] = _status_entry("BSE", "empty", count=0)
        print(f"BSE : {len(bse_raw)} record(s)")
    except Exception as e:
        sources["BSE"] = _status_entry("BSE", "error", error=str(e))
        print(f"BSE : ERROR {e}")
    _write_status(sources)

    # --- merge + store ---
    if frames:
        combined = pd.concat(frames, ignore_index=True)
        merged = storage.upsert(combined)
        total_rows = len(merged)
        print(f"\nStored {len(combined)} new/updated row(s) -> {config.CSV_FILE}")
        print(f"Datastore now holds {total_rows} row(s).")
    else:
        total_rows = len(storage.load(prepared=False))
        print(f"\nNo new rows fetched. Datastore unchanged ({total_rows} row(s)).")

    _write_status(sources)
    return {"sources": sources, "total_rows": total_rows,
            "nse": sources.get("NSE", {}).get("count", 0),
            "bse": sources.get("BSE", {}).get("count", 0)}


def load_status() -> dict:
    """Read the last-fetch per-source status (empty dict if never fetched)."""
    try:
        return json.loads(config.STATUS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _main() -> None:
    ap = argparse.ArgumentParser(description="Fetch live insider data from NSE + BSE")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--refresh-master", action="store_true")
    args = ap.parse_args()
    fetch_all(days=args.days, refresh_master=args.refresh_master)


if __name__ == "__main__":
    _main()
