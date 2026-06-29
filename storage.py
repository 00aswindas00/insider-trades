"""File-based storage layer (NO DATABASE).

The whole "datastore" is one CSV file read into a pandas DataFrame. Derived
columns (price, % change, buy/sell direction) are computed on load so they are
always consistent and never get stale on disk.
"""
from __future__ import annotations

import pandas as pd

import config

# Columns that are actually persisted to the CSV.
STORE_COLS = [
    "exchange", "symbol", "scrip_code", "isin", "company_name", "sector", "industry",
    "insider_name", "person_category", "security_type", "txn_type", "acq_mode",
    "qty", "value_inr", "shares_before", "pct_before", "shares_after", "pct_after",
    "trade_date_from", "trade_date_to", "intimation_date", "broadcast_ts",
    "regulation", "filing_url", "remarks", "dedup_key",
]

DATE_COLS = ["trade_date_from", "trade_date_to", "intimation_date", "broadcast_ts"]
NUM_COLS = ["qty", "value_inr", "shares_before", "pct_before", "shares_after", "pct_after"]


def _empty() -> pd.DataFrame:
    return pd.DataFrame(columns=STORE_COLS)


def classify_dir(txn_type: object) -> str:
    """Normalize the many transaction-type labels into a coarse direction.

    Handles both NSE values (Buy/Sell/Pledge) and BSE SUBCATNAME wording
    (Acquisition/Disposal/Closure of Trading Window/Revocation of pledge ...).
    Order matters: check revoke/invoke before 'pledge'.
    """
    s = str(txn_type).lower()
    if "trading window" in s or "window closure" in s:
        return "Compliance"
    if "revoc" in s or "release" in s:
        return "Release"
    if "invoc" in s:
        return "Invoke"
    if "pledge" in s or "encumb" in s or "lien" in s:
        return "Pledge"
    if any(k in s for k in ("buy", "acqui", "purchase", "allot", "subscrib")):
        return "Buy"
    if any(k in s for k in ("sell", "sale", "dispos")):
        return "Sell"
    # SAST substantial-acquisition disclosures (Reg 29/31/10): the buy/sell
    # direction is inside the PDF, so bucket them as "SAST" rather than "Other".
    if "sast" in s or "reg. 29" in s or "reg 29" in s or "reg. 31" in s or "reg. 10" in s:
        return "SAST"
    return "Other"


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """Coerce dtypes and add derived columns. Safe to call on an empty frame."""
    df = df.copy()
    for c in STORE_COLS:
        if c not in df.columns:
            df[c] = pd.NA
    for c in NUM_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in DATE_COLS:
        # Mixed sources: BSE uses ISO (2026-06-29T20:58:47), NSE uses dd-mm/dd-Mon.
        df[c] = pd.to_datetime(df[c], errors="coerce", format="mixed", dayfirst=True)

    # Derived (not persisted)
    qty = df["qty"].replace(0, pd.NA)
    df["price_inr"] = (df["value_inr"] / qty).round(2)
    df["pct_change"] = (df["pct_after"] - df["pct_before"]).round(2)
    df["txn_dir"] = df["txn_type"].map(classify_dir)
    return df


def load(prepared: bool = True) -> pd.DataFrame:
    if config.CSV_FILE.exists():
        df = pd.read_csv(config.CSV_FILE, dtype=str)
    else:
        df = _empty()
    return prepare(df) if prepared else df


def save(df: pd.DataFrame) -> None:
    cols = [c for c in STORE_COLS if c in df.columns]
    df[cols].to_csv(config.CSV_FILE, index=False)


def upsert(new_df: pd.DataFrame) -> pd.DataFrame:
    """Merge new rows with existing, dedupe on dedup_key, persist, return all."""
    if new_df is None or new_df.empty:
        return load(prepared=False)
    existing = load(prepared=False)
    merged = pd.concat([existing, new_df], ignore_index=True)
    merged = merged.drop_duplicates(subset=["dedup_key"], keep="last")
    save(merged)
    return merged
