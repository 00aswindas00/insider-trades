"""Fetch insider-trading (PIT) disclosures from NSE.

NSE blocks "naked" requests, so we:
  1) hit normal pages first to collect cookies,
  2) send browser-like headers + Referer,
  3) reuse the same session for the JSON API call.

If `curl_cffi` is installed we use it to also match a real Chrome TLS fingerprint
(NSE sometimes returns empty data to datacenter IPs otherwise). Otherwise we fall
back to plain `requests`.

Usage:
    python ingest_nse.py            # fetch last 7 days, store to CSV
    python ingest_nse.py --days 30
    python ingest_nse.py --symbol RELIANCE
    python ingest_nse.py --peek     # print field names of the first record (for mapping)
"""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta

import config

try:  # optional, better at getting past NSE's bot protection
    from curl_cffi import requests as _http
    _IMPERSONATE = {"impersonate": "chrome"}
except Exception:  # pragma: no cover - fallback
    import requests as _http
    _IMPERSONATE = {}


def _session():
    if _IMPERSONATE:
        return _http.Session(**_IMPERSONATE)
    return _http.Session()


def fetch_pit(days: int = 7, symbol: str | None = None, archive: bool = True) -> list[dict]:
    """Return a list of raw PIT records for the given window."""
    s = _session()
    # 1) bootstrap cookies
    s.get(config.NSE_BASE, headers=config.HEADERS, timeout=20)
    s.get(config.NSE_PIT_REFERER, headers=config.HEADERS, timeout=20)

    to_d = date.today()
    frm = to_d - timedelta(days=days)
    params = {
        "index": "equities",
        "from_date": frm.strftime("%d-%m-%Y"),
        "to_date": to_d.strftime("%d-%m-%Y"),
    }
    if symbol:
        params["symbol"] = symbol

    headers = dict(config.HEADERS)
    headers["Referer"] = config.NSE_PIT_REFERER
    r = s.get(config.NSE_PIT_API, params=params, headers=headers, timeout=30)
    r.raise_for_status()
    data = r.json().get("data", []) or []

    if archive and data:
        stamp = to_d.strftime("%Y%m%d")
        (config.RAW_DIR / f"nse_pit_{stamp}.json").write_text(
            json.dumps(data, indent=2), encoding="utf-8"
        )
    return data


def _main() -> None:
    ap = argparse.ArgumentParser(description="Fetch NSE insider-trading (PIT) data")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--symbol", default=None)
    ap.add_argument("--peek", action="store_true", help="print first record's keys and exit")
    args = ap.parse_args()

    data = fetch_pit(days=args.days, symbol=args.symbol)
    print(f"fetched {len(data)} record(s)")
    if not data:
        print("No records (empty window, or NSE soft-blocked this IP). "
              "Try a wider --days, run from an Indian IP, or install curl_cffi.")
        return
    if args.peek:
        print("First record keys:")
        for k, v in data[0].items():
            print(f"  {k!r}: {str(v)[:60]!r}")
        return

    # store
    import normalize
    import storage
    df = normalize.to_dataframe(data)
    merged = storage.upsert(df)
    print(f"stored -> {config.CSV_FILE}  (total rows: {len(merged)})")


if __name__ == "__main__":
    _main()
