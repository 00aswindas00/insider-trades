"""Map raw NSE PIT records into the canonical schema.

IMPORTANT: NSE's /api/corporates-pit returns {"acqNameList": [...], "data": [...]}.
The exact inner field names of each record in `data` can change. This mapper is
defensive (tries several key spellings) and keeps the original record archived as
raw JSON. If a field comes through blank, run `python ingest_nse.py --peek` to dump
the live keys and adjust the spellings below.
"""
from __future__ import annotations

import hashlib

import pandas as pd

from storage import STORE_COLS


def _g(rec: dict, *keys, default=None):
    for k in keys:
        v = rec.get(k)
        if v not in (None, "", "-"):
            return v
    return default


def _num(x) -> float | None:
    if x is None:
        return None
    s = str(x).replace(",", "").strip()
    if s in ("", "-", "NA", "N/A", "nan", "None"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _dedup_key(*parts) -> str:
    raw = "|".join("" if p is None else str(p) for p in parts)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def map_record(rec: dict, exchange: str = "NSE") -> dict:
    d = {c: None for c in STORE_COLS}
    d["exchange"] = exchange
    d["symbol"] = _g(rec, "symbol")
    d["isin"] = _g(rec, "isin", "ISIN")
    d["company_name"] = _g(rec, "company", "companyName")
    d["insider_name"] = _g(rec, "acqName", "name")
    d["person_category"] = _g(rec, "personCategory", "category")
    d["security_type"] = _g(rec, "secType", "securityType")
    d["txn_type"] = _g(rec, "tdpTransactionType", "transactionType", "buySell")
    d["acq_mode"] = _g(rec, "acqMode", "modeOfAcquisition")
    d["qty"] = _num(_g(rec, "secAcq", "noOfSecurities"))
    d["value_inr"] = _num(_g(rec, "secVal", "value"))
    d["shares_before"] = _num(_g(rec, "befAcqSharesNo"))
    d["pct_before"] = _num(_g(rec, "befAcqSharesPer"))
    d["shares_after"] = _num(_g(rec, "afterAcqSharesNo"))
    d["pct_after"] = _num(_g(rec, "afterAcqSharesPer"))
    d["trade_date_from"] = _g(rec, "acqfromDt", "fromDate")
    d["trade_date_to"] = _g(rec, "acqtoDt", "toDate")
    d["intimation_date"] = _g(rec, "intimDt", "dateOfIntimation")
    d["broadcast_ts"] = _g(rec, "date", "broadcastDate", "exchangeBroadcastTime")
    d["regulation"] = _g(rec, "anex", "regulation")
    d["filing_url"] = _g(rec, "xbrl", "attachment")
    d["remarks"] = _g(rec, "remarks", "tdpRemarks")
    d["dedup_key"] = _dedup_key(
        d["symbol"], d["insider_name"], d["trade_date_from"],
        d["qty"], d["value_inr"], d["txn_type"],
    )
    return d


def to_dataframe(records: list[dict], exchange: str = "NSE") -> pd.DataFrame:
    rows = [map_record(r, exchange) for r in (records or [])]
    return pd.DataFrame(rows, columns=STORE_COLS)


# ---------------------------------------------------------------------------
# BSE mapping
#
# BSE exposes insider/SAST events through its corporate-announcements API. The
# JSON carries the event (company, date, sub-category, PDF link) but NOT the
# numeric transaction fields (qty/price/value) -- those live inside the attached
# PDF. So BSE rows populate the "what/who-company/when/link" columns; the numeric
# columns stay blank unless you add a PDF parser later.
# ---------------------------------------------------------------------------
import config  # noqa: E402
import securities  # noqa: E402


def _bse_regulation(text: str) -> str:
    t = (text or "").lower()
    if "sast" in t or "29(" in t or "reg. 29" in t or "regulation 29" in t:
        return "SAST 29"
    if "7(2)" in t or "7 (2)" in t:
        return "PIT 7(2)"
    if "7(1)" in t or "7 (1)" in t:
        return "PIT 7(1)"
    return ""


def map_bse_record(rec: dict) -> dict:
    d = {c: None for c in STORE_COLS}
    scrip = _g(rec, "SCRIP_CD", "scrip_cd")
    meta = securities.lookup(scrip)

    subcat = _g(rec, "SUBCATNAME", default="")
    headline = _g(rec, "HEADLINE", "NEWSSUB", default="")
    attach = _g(rec, "ATTACHMENTNAME")

    d["exchange"] = "BSE"
    d["scrip_code"] = scrip
    d["symbol"] = meta.get("symbol")
    d["isin"] = meta.get("isin")
    d["company_name"] = _g(rec, "SLONGNAME") or meta.get("issuer")
    d["txn_type"] = subcat                       # e.g. "Acquisition", "Closure of Trading Window"
    d["broadcast_ts"] = _g(rec, "NEWS_DT", "DissemDT", "DT_TM")
    d["regulation"] = _bse_regulation(f"{subcat} {headline}")
    d["filing_url"] = f"{config.BSE_ATTACH_BASE}/{attach}" if attach else _g(rec, "NSURL")
    d["remarks"] = headline
    # numeric/insider fields are inside the PDF -> left as None
    d["dedup_key"] = _dedup_key("BSE", _g(rec, "NEWSID"))
    return d


def bse_to_dataframe(records: list[dict]) -> pd.DataFrame:
    rows = [map_bse_record(r) for r in (records or [])]
    return pd.DataFrame(rows, columns=STORE_COLS)
