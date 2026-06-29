"""Configuration and constants for the no-DB Indian insider tracker.

Storage is plain files on disk (CSV), no database. All paths are relative to
this file so the project is portable.
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
RAW_DIR = DATA_DIR / "raw"          # archived raw JSON pulls (your "source of truth")
DATA_DIR.mkdir(exist_ok=True)
RAW_DIR.mkdir(exist_ok=True)

# The single CSV file that acts as our datastore (the "no-DB" part).
CSV_FILE = DATA_DIR / "insider_txn.csv"

# --- NSE endpoints / headers -------------------------------------------------
NSE_BASE = "https://www.nseindia.com"
NSE_PIT_REFERER = f"{NSE_BASE}/companies-listing/corporate-filings-insider-trading"
NSE_PIT_API = f"{NSE_BASE}/api/corporates-pit"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

# --- Analytics knobs ---------------------------------------------------------
CLUSTER_MIN_INSIDERS = 2      # >= N distinct insiders buying the same symbol = cluster
CLUSTER_WINDOW_DAYS = 14      # within this many days of the latest filing
PIT_VALUE_TRIGGER_INR = 1_000_000   # SEBI PIT Reg 7(2) ~ Rs 10 lakh disclosure trigger

# --- BSE endpoints / headers -------------------------------------------------
BSE_BASE = "https://www.bseindia.com"
BSE_ANN_API = "https://api.bseindia.com/BseIndiaAPI/api/AnnSubCategoryGetData/w"
BSE_SCRIP_MASTER_API = "https://api.bseindia.com/BseIndiaAPI/api/LitsOfScripCSVDownload/w"
BSE_ATTACH_BASE = "https://www.bseindia.com/xml-data/corpfiling/AttachLive"
BSE_INSIDER_CATEGORY = "Insider Trading / SAST"

BSE_HEADERS = {
    "User-Agent": HEADERS["User-Agent"],
    "Referer": f"{BSE_BASE}/",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}

# Cached BSE security master (scrip code <-> symbol <-> ISIN <-> issuer)
BSE_SECURITIES_FILE = DATA_DIR / "bse_securities.csv"

# --- Source health / fallback redirect ---------------------------------------
# Human-facing exchange pages shown as a clickable fallback whenever a source
# fails to respond, errors, or returns no data.
SOURCE_PAGES = {
    "NSE": {
        "label": "NSE - Corporate Filings: Insider Trading",
        "url": "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading",
    },
    "BSE": {
        "label": "BSE - Corporate Announcements (Insider Trading / SAST)",
        "url": "https://www.bseindia.com/corporates/ann.html",
    },
}

# Last-fetch status per source, written by fetch_all and read by the web app.
STATUS_FILE = DATA_DIR / "source_status.json"
