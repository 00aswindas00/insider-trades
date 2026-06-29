"""BSE security master: scrip code <-> symbol <-> ISIN <-> issuer.

Downloaded once from BSE's public CSV and cached to data/bse_securities.csv.
Used to enrich BSE announcement rows (which only carry a numeric scrip code)
with a stock symbol and ISIN, so NSE and BSE rows can be deduped on ISIN.
"""
from __future__ import annotations

from io import StringIO

import pandas as pd
import requests

import config

_MAP: dict | None = None


def refresh_master() -> pd.DataFrame:
    """Download the BSE equity security master and cache it locally."""
    s = requests.Session()
    s.headers.update(config.BSE_HEADERS)
    s.get(config.BSE_BASE, timeout=30)  # warm cookies
    r = s.get(config.BSE_SCRIP_MASTER_API,
              params={"segment": "Equity", "status": "Active", "Group": "", "Scripcode": ""},
              timeout=60)
    r.raise_for_status()
    df = pd.read_csv(StringIO(r.text), usecols=range(9), index_col=False, engine="python")
    df.to_csv(config.BSE_SECURITIES_FILE, index=False)
    return df


def _load_master() -> pd.DataFrame:
    if config.BSE_SECURITIES_FILE.exists():
        return pd.read_csv(config.BSE_SECURITIES_FILE, dtype=str)
    return refresh_master()


def _build_map() -> dict:
    global _MAP
    if _MAP is not None:
        return _MAP
    try:
        df = _load_master()
    except Exception:
        _MAP = {}
        return _MAP
    m = {}
    for _, r in df.iterrows():
        code = str(r.get("Security Code", "")).strip()
        if not code or code.lower() == "nan":
            continue
        m[code] = {
            "symbol": str(r.get("Security Id", "") or "").strip().upper(),
            "isin": str(r.get("ISIN No", "") or "").strip(),
            "issuer": str(r.get("Issuer Name", "") or "").strip(),
        }
    _MAP = m
    return _MAP


def lookup(scrip_code) -> dict:
    """Return {'symbol','isin','issuer'} for a BSE scrip code (empty dict if unknown)."""
    if scrip_code is None:
        return {}
    return _build_map().get(str(scrip_code).strip(), {})
