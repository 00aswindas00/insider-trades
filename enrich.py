"""Lightweight, in-memory enrichment (no DB, no external calls required).

Currently: detect "cluster buys" = multiple distinct insiders buying the same
symbol within a recent window. This is the headline OpenInsider signal.

Extend here later: join a securities master for sector/industry, attach EOD
prices to compute post-disclosure returns (1d/1w/1m), etc.
"""
from __future__ import annotations

import pandas as pd

import config


def add_clusters(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["is_cluster"] = False
    df["n_insiders"] = 1
    if df.empty:
        return df

    buys = df[df["txn_dir"] == "Buy"].copy()
    if buys.empty:
        return df

    # Restrict to a recent window relative to the latest filing we have.
    if buys["broadcast_ts"].notna().any():
        latest = buys["broadcast_ts"].max()
        cutoff = latest - pd.Timedelta(days=config.CLUSTER_WINDOW_DAYS)
        buys = buys[buys["broadcast_ts"].isna() | (buys["broadcast_ts"] >= cutoff)]

    counts = buys.groupby("symbol")["insider_name"].nunique()
    df["n_insiders"] = df["symbol"].map(counts).fillna(1).astype(int)

    cluster_syms = counts[counts >= config.CLUSTER_MIN_INSIDERS].index
    df["is_cluster"] = df["symbol"].isin(cluster_syms) & (df["txn_dir"] == "Buy")
    return df
