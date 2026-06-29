"""Pure-pandas screener. Mirrors OpenInsider's filter set, India-flavored.

All filtering happens in memory on the DataFrame loaded from the CSV.
"""
from __future__ import annotations

import pandas as pd

SORT_MAP = {
    "filing": "broadcast_ts",
    "trade": "trade_date_from",
    "ticker": "symbol",
    "value": "value_inr",
}


def screen(
    df: pd.DataFrame,
    symbol: str | None = None,
    insider: str | None = None,
    direction: str | None = None,       # Buy / Sell / Pledge / ...
    category: str | None = None,        # Promoter / Director / KMP / ...
    exchange: str | None = None,        # NSE / BSE
    val_min: float | None = None,
    val_max: float | None = None,
    own_chg_min: float | None = None,
    frm=None,
    to=None,
    cluster: bool = False,
    sort: str = "filing",
    desc: bool = True,
    limit: int = 100,
    page: int = 1,
) -> pd.DataFrame:
    out = df
    if symbol:
        out = out[out["symbol"].fillna("").str.contains(symbol, case=False)]
    if insider:
        out = out[out["insider_name"].fillna("").str.contains(insider, case=False)]
    if direction:
        out = out[out["txn_dir"] == direction]
    if category:
        out = out[out["person_category"].fillna("").str.contains(category, case=False)]
    if exchange:
        out = out[out["exchange"] == exchange]
    if val_min is not None:
        out = out[out["value_inr"].fillna(0) >= val_min]
    if val_max is not None:
        out = out[out["value_inr"].fillna(0) <= val_max]
    if own_chg_min is not None:
        out = out[out["pct_change"].fillna(0) >= own_chg_min]
    if frm is not None:
        out = out[out["broadcast_ts"] >= pd.to_datetime(frm)]
    if to is not None:
        out = out[out["broadcast_ts"] <= pd.to_datetime(to)]
    if cluster and "is_cluster" in out.columns:
        out = out[out["is_cluster"] == True]  # noqa: E712

    col = SORT_MAP.get(sort, "broadcast_ts")
    if col in out.columns:
        out = out.sort_values(col, ascending=not desc, na_position="last")

    start = max(0, (page - 1) * limit)
    return out.iloc[start:start + limit]
