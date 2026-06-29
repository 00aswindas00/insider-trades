"""FastAPI app: screener API + HTML UI, served from an in-memory DataFrame.

No database. On startup (and on /refresh) we load the CSV into memory, enrich it,
and serve filtered views. Run with:

    uvicorn api:app --reload
    # then open http://127.0.0.1:8000
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

import enrich
import screener
import storage

app = FastAPI(title="Indian Insider Tracker (no-DB)")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

_CACHE: dict[str, pd.DataFrame | None] = {"df": None}


def get_df(force: bool = False) -> pd.DataFrame:
    if _CACHE["df"] is None or force:
        _CACHE["df"] = enrich.add_clusters(storage.load())
    return _CACHE["df"]


@app.on_event("startup")
def _startup_autofetch():
    """On first run with an empty datastore, pull live data so the UI isn't blank.

    Set env var NO_AUTOFETCH=1 to skip (e.g. for fast restarts).
    """
    import os
    if os.environ.get("NO_AUTOFETCH") != "1" and storage.load(prepared=False).empty:
        try:
            import fetch_all
            print("[startup] empty datastore -> fetching live data (NSE + BSE)...")
            fetch_all.fetch_all(days=7)
        except Exception as e:
            print(f"[startup] live fetch skipped: {e}")
    get_df(force=True)


# ---- formatting helpers -----------------------------------------------------
def _s(v) -> str:
    """Safe string: NaN/None -> '' (note: `nan or ''` returns nan, so guard explicitly)."""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return "" if v is None else str(v)


def _fmt_inr(v) -> str:
    if pd.isna(v):
        return ""
    v = float(v)
    sign = "-" if v < 0 else ""
    return f"{sign}\u20b9{abs(v):,.0f}"


def _fmt_num(v) -> str:
    if pd.isna(v):
        return ""
    return f"{float(v):+,.0f}"


def _fmt_pct(v) -> str:
    if pd.isna(v):
        return ""
    return f"{float(v):+.2f}%"


def _fmt_date(v) -> str:
    if pd.isna(v):
        return ""
    return pd.to_datetime(v).strftime("%Y-%m-%d")


def to_rows(df: pd.DataFrame) -> list[dict]:
    rows = []
    for _, r in df.iterrows():
        ni = r.get("n_insiders")
        rows.append({
            "broadcast": _fmt_date(r.get("broadcast_ts")),
            "trade_date": _fmt_date(r.get("trade_date_from")),
            "exchange": _s(r.get("exchange")),
            "symbol": _s(r.get("symbol")),
            "company": _s(r.get("company_name")),
            "insider": _s(r.get("insider_name")),
            "category": _s(r.get("person_category")),
            "dir": _s(r.get("txn_dir")),
            "txn_type": _s(r.get("txn_type")),
            "qty": _fmt_num(r.get("qty")),
            "value": _fmt_inr(r.get("value_inr")),
            "pct_after": _fmt_pct(r.get("pct_after")),
            "pct_change": _fmt_pct(r.get("pct_change")),
            "cluster": bool(r.get("is_cluster")),
            "n_insiders": 1 if pd.isna(ni) else int(ni),
            "url": _s(r.get("filing_url")),
        })
    return rows


def source_notices() -> list[dict]:
    """Build UI notices for any source that errored or returned no data.

    Read from the status file written by the last fetch_all run. Each notice
    carries a clickable link to the official exchange page so the user can
    check the source directly.
    """
    import fetch_all
    notices = []
    for name, s in (fetch_all.load_status() or {}).items():
        st = s.get("status")
        if st == "ok":
            continue
        if st == "error":
            msg = f"is not responding ({s.get('error') or 'request failed'})."
        elif st == "empty" and name == "NSE":
            msg = "returned no data (commonly IP-blocked outside India)."
        elif st == "empty":
            msg = "returned no disclosures for the latest window."
        else:
            msg = f"status: {st}."
        notices.append({"source": name, "status": st, "message": msg,
                        "label": s.get("label", name), "url": s.get("url"),
                        "checked_at": s.get("checked_at")})
    return notices


def render(request: Request, title: str, result: pd.DataFrame, total: int):
    # Starlette's modern signature is TemplateResponse(request, name, context)
    return templates.TemplateResponse(
        request,
        "index.html",
        {"title": title, "rows": to_rows(result), "count": len(result), "total": total,
         "notices": source_notices(),
         "source_pages": list(__import__("config").SOURCE_PAGES.values())},
    )


# ---- HTML views -------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def home(request: Request, symbol: str | None = None, insider: str | None = None,
         direction: str | None = None, category: str | None = None,
         exchange: str | None = None, val_min: float | None = None,
         cluster: bool = False, sort: str = "filing", limit: int = 100, page: int = 1):
    df = get_df()
    res = screener.screen(df, symbol=symbol, insider=insider, direction=direction,
                          category=category, exchange=exchange, val_min=val_min,
                          cluster=cluster, sort=sort, limit=limit, page=page)
    return render(request, "Latest Insider Trading", res, len(df))


@app.get("/latest-promoter-buys", response_class=HTMLResponse)
def promoter_buys(request: Request):
    df = get_df()
    res = screener.screen(df, direction="Buy", category="Promoter", sort="filing")
    return render(request, "Latest Promoter Buys", res, len(df))


@app.get("/latest-cluster-buys", response_class=HTMLResponse)
def cluster_buys(request: Request):
    df = get_df()
    res = screener.screen(df, direction="Buy", cluster=True, sort="filing")
    return render(request, "Latest Cluster Buys", res, len(df))


@app.get("/top-buys-week", response_class=HTMLResponse)
def top_buys_week(request: Request):
    df = get_df()
    frm = date.today() - timedelta(days=7)
    res = screener.screen(df, direction="Buy", frm=frm, sort="value")
    return render(request, "Top Buys (Past Week, by Value)", res, len(df))


@app.get("/latest-sast", response_class=HTMLResponse)
def latest_sast(request: Request):
    df = get_df()
    res = screener.screen(df, direction="SAST", sort="filing")
    return render(request, "Latest SAST Substantial-Acquisition Disclosures", res, len(df))


# ---- JSON API ---------------------------------------------------------------
@app.get("/api/screener")
def api_screener(symbol: str | None = None, insider: str | None = None,
                 direction: str | None = None, category: str | None = None,
                 exchange: str | None = None, val_min: float | None = None,
                 val_max: float | None = None, own_chg_min: float | None = None,
                 cluster: bool = False, sort: str = "filing",
                 limit: int = 100, page: int = 1):
    df = get_df()
    res = screener.screen(df, symbol=symbol, insider=insider, direction=direction,
                          category=category, exchange=exchange, val_min=val_min,
                          val_max=val_max, own_chg_min=own_chg_min, cluster=cluster,
                          sort=sort, limit=limit, page=page)
    return JSONResponse(to_rows(res))


@app.get("/refresh")
def refresh(days: int = 7):
    """Pull fresh live data from NSE + BSE, store to CSV, reload cache.

    NSE may return 0 from non-Indian/datacenter IPs; BSE generally works.
    """
    try:
        import fetch_all
        summary = fetch_all.fetch_all(days=days)
        get_df(force=True)
        return {"ok": True, **summary}
    except Exception as e:  # network/bot-block/etc.
        return JSONResponse({"ok": False, "error": str(e)}, status_code=502)
