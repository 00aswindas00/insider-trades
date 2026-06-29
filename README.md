# Indian Insider Tracker (no-database)

An OpenInsider-style insider-trading screener for the **Indian market**, built with
**no database** — the datastore is a single CSV file read into a pandas DataFrame in
memory. Data is fetched **live from the exchanges** (no demo/sample data).

```
NSE  /api/corporates-pit ----\
                              >--  normalize  ->  data/insider_txn.csv  ->  pandas (in-memory)  ->  FastAPI + HTML
BSE  announcements (PIT/SAST)-/
```

## Data sources (authorized institutions)
| Source | What it gives | Notes |
|--------|---------------|-------|
| **NSE** `/api/corporates-pit` | Structured per-transaction PIT disclosures (insider, qty, value, % holding) | Best structured data. NSE **soft-blocks datacenter / non-Indian IPs** (returns 0 rows) — run from an Indian IP or install `curl_cffi`. |
| **BSE** announcements, category `Insider Trading / SAST` | The event: company, date, sub-category, and a **PDF** filing link | Works from most IPs. Numeric fields (qty/value) live **inside the PDF**, so those columns stay blank until you add a PDF parser. |
| **BSE** security master | scrip code ↔ symbol ↔ ISIN ↔ issuer | Used to enrich BSE rows and dedupe NSE+BSE on ISIN. |

> **SEBI** is the *regulator* — it defines the disclosure rules (PIT Regulations 2015,
> SAST 2011) but does **not** publish a clean per-transaction feed. The actual filings
> live at the exchanges (NSE/BSE), which is why those are the data sources.

## What you get
- A filterable web table (buys/sells/pledge, promoter/director/KMP, value, dates).
- Prebuilt screens: Promoter Buys, Cluster Buys, Top Buys (week).
- A JSON API (`/api/screener`) whose params mirror OpenInsider.
- Live fetch from NSE + BSE, deduped into one canonical table.

## Project layout
```
indian-insider/
  config.py        # paths, NSE + BSE endpoints, knobs
  storage.py       # CSV load/save/upsert + derived columns (the "no-DB" layer)
  securities.py    # BSE scrip<->symbol<->ISIN master (cached)
  normalize.py     # raw NSE/BSE record -> canonical schema (+ dedupe key)
  ingest_nse.py    # fetch from NSE (cookie bootstrap; curl_cffi optional)
  ingest_bse.py    # fetch BSE "Insider Trading / SAST" announcements (paginated)
  fetch_all.py     # orchestrates NSE + BSE -> store (the main entry point)
  enrich.py        # cluster-buy detection (extend with prices/sector later)
  screener.py      # pure-pandas filtering
  api.py           # FastAPI app + HTML UI (auto-fetches on first run)
  templates/index.html
  data/            # insider_txn.csv + bse_securities.csv + raw/ JSON archive
```

## How to run

### 1. Install (one time)
```bash
cd indian-insider
python -m venv venv
venv\Scripts\activate            # Windows (cmd / PowerShell)
# source venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
```

### 2. Fetch live data from the exchanges
```bash
python fetch_all.py --days 30                 # NSE + BSE, last 30 days
python fetch_all.py --days 30 --refresh-master  # also refresh BSE scrip<->ISIN master
```
You'll see a per-source summary, e.g. `NSE : 0 record(s)` (if your IP is blocked) and
`BSE : 137 record(s)`. Data is written to `data/insider_txn.csv`.

### 3. Start the server
```bash
python -m uvicorn api:app --reload --port 8000
```
Then open **http://127.0.0.1:8000**.

> On the **first** run with an empty datastore, the server auto-fetches live data
> (NSE + BSE, last 7 days) so the page isn't blank. Set `NO_AUTOFETCH=1` to skip that.
> Use `python -m uvicorn ...` (not bare `uvicorn`) — on Windows the Scripts folder is
> often not on PATH.

### 4. Pages to open
| URL | View |
|-----|------|
| http://127.0.0.1:8000/ | Latest Insider Trading (with filters) |
| http://127.0.0.1:8000/latest-promoter-buys | Promoter buys |
| http://127.0.0.1:8000/latest-cluster-buys | Cluster buys |
| http://127.0.0.1:8000/top-buys-week | Top buys this week by value |
| http://127.0.0.1:8000/api/screener?direction=Buy | JSON API |
| http://127.0.0.1:8000/refresh?days=30 | Re-fetch live data, then reload pages |

### 5. Stop the server
Press **Ctrl+C** in the terminal running uvicorn.

> Port 8000 busy? Use another, e.g. `python -m uvicorn api:app --port 8077`.

## Fetch options
```bash
python fetch_all.py --days 30          # both exchanges
python ingest_bse.py --days 30         # BSE only
python ingest_nse.py --days 30         # NSE only
python ingest_nse.py --peek            # print live NSE field names (for mapping)
```

### If NSE returns 0 rows
NSE blocks automated / datacenter / non-Indian requests. Mitigations:
- `pip install curl_cffi` (matches a real Chrome TLS fingerprint) — `ingest_nse`
  uses it automatically if present.
- Run from an Indian residential IP, and don't hammer the endpoint.
- `python ingest_nse.py --peek` confirms the live field names; if NSE renamed a
  field, adjust the spellings in `normalize.map_record`.

BSE generally works regardless of IP, so you'll still get live data.

## Source health & fallback links
Every fetch records each source's status to `data/source_status.json` (ok / empty /
error). When a source **doesn't respond, errors, or returns no data**, the web app
shows a banner at the top of every page with a **clickable link to that exchange's
official page**, so you can check it directly:
- NSE - Corporate Filings: Insider Trading
- BSE - Corporate Announcements (Insider Trading / SAST)

So if NSE is IP-blocked (returns 0) you'll see a yellow "NSE returned no data" notice
with an "Open NSE site" link; if a host times out you'll see a red "is not responding"
notice with the site link. The same official links also appear on the empty-state
screen when there's no data yet.

## JSON API examples
```
GET /api/screener?direction=Buy&val_min=1000000&sort=value
GET /api/screener?exchange=BSE
GET /api/screener?category=Promoter
GET /api/screener?cluster=true
```

## Canonical fields (CSV columns)
`exchange, symbol, isin, company_name, insider_name, person_category,
security_type, txn_type, acq_mode, qty, value_inr, shares_before, pct_before,
shares_after, pct_after, trade_date_from, trade_date_to, intimation_date,
broadcast_ts, regulation, filing_url, remarks, dedup_key`
(plus derived-on-load: `price_inr, pct_change, txn_dir`, and `is_cluster, n_insiders`.)

> NSE rows populate the numeric columns. BSE rows populate company/date/type/link,
> with `filing_url` pointing to the PDF; `qty`/`value_inr` stay blank until a PDF
> parser is added.

## Extend it
- **BSE numbers**: add a PDF parser for the `filing_url` attachment to fill qty/value/price.
- **Prices/returns**: in `enrich.py`, join EOD prices to compute 1d/1w/1m post-disclosure moves.
- **Alerts**: schedule `fetch_all.py` (cron / Task Scheduler) + email/Telegram on new cluster buys.

## Scaling beyond CSV (still "no DB"-ish)
The CSV works for tens of thousands of rows. If it grows, switch `storage.py` to
**Parquet** (`df.to_parquet`, needs `pyarrow`) or **DuckDB** (an embedded file, no
server) without changing the rest of the app.

## Legal / disclaimer
NSE/BSE Terms of Use restrict automated access and commercial redistribution of
their data. This project is for **educational/personal** use. For anything public
or commercial, use licensed exchange data. Insider-signal tools are informational
only and are **not investment advice**. Verify all SEBI/NSE/BSE rules and endpoints
against primary sources.
