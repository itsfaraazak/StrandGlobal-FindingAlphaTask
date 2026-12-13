"""Loader for the firm's (Strand) in-sample data. UTC, bars stamped by START minute.

DATA RULE (Hugo): sample is 2016-01-01 .. 2021-12-31. Anything else is dropped on load.
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
X = ROOT / "data" / "strand" / "x"
CACHE = ROOT / "data" / "strand" / "pq"
CACHE.mkdir(parents=True, exist_ok=True)
START = pd.Timestamp("2016-01-01", tz="UTC")
CUTOFF = pd.Timestamp("2022-01-01", tz="UTC")

PRICE_FILES = {
    "US500": "US500_price_trades_1min_IS_2016-10_to_2021-12/US500_price_trades_1min_IS_2016-10_to_2021-12.csv",
    "US100": "US100_price_trades_1min_IS_2016-10_to_2021-12/US100_price_trades_1min_IS_2016-10_to_2021-12.csv",
    "US2000": "US2000_price_trades_1min_IS_2016-10_to_2021-12/US2000_price_trades_1min_IS_2016-10_to_2021-12.csv",
    "DE40": "DE40_price_trades_1min_IS_2016-10_to_2021-12/DE40_price_trades_1min_IS_2016-10_to_2021-12.csv",
    "AUS200": "AUS200_price_trades_1min_IS_2016-10_to_2021-12/AUS200_price_trades_1min_IS_2016-10_to_2021-12.csv",
    "USDJPY": "USDJPY_price_midpoint_1min_IS_2016-11_to_2021-12/USDJPY_price_midpoint_1min_IS_2016-11_to_2021-12.csv",
    "EURUSD": "EURUSD_price_midpoint_1min_IS_2016-11_to_2021-12/EURUSD_price_midpoint_1min_IS_2016-11_to_2021-12.csv",
    "GBPUSD": "GBPUSD_price_midpoint_1min_IS_2016-11_to_2021-12/GBPUSD_price_midpoint_1min_IS_2016-11_to_2021-12.csv",
    "AUDUSD": "AUDUSD_price_midpoint_1min_IS_2016-11_to_2021-12/AUDUSD_price_midpoint_1min_IS_2016-11_to_2021-12.csv",
    "USDCAD": "fx_prices_1min_USDCAD_IS_2016-11_to_2021-12/USDCAD_IS_2016-11_to_2021-12.csv",
    "EURJPY": "fx_prices_1min_EURJPY_IS_2016-11_to_2021-12/EURJPY_IS_2016-11_to_2021-12.csv",
    "EURGBP": "fx_prices_1min_PARTIAL_download_in_progress_EURGBP_IS_2018-07_to_2021-12/EURGBP_IS_2018-07_to_2021-12.csv",
}


def _clip(d: pd.DataFrame) -> pd.DataFrame:
    d = d[~d.index.duplicated()].sort_index()
    return d[(d.index >= START) & (d.index < CUTOFF)]


def m1(sym: str) -> pd.DataFrame:
    """1-minute OHLC, index = bar START (UTC)."""
    pq = CACHE / f"{sym}.parquet"
    if pq.exists():
        return pd.read_parquet(pq)
    if sym in PRICE_FILES:
        d = pd.read_csv(X / PRICE_FILES[sym], usecols=["time_utc", "open", "high", "low", "close"])
        d.index = pd.to_datetime(d.pop("time_utc")).dt.tz_localize("UTC")
    elif sym in ("US30", "DIA", "DJX_IV"):
        sub = {"US30": "us30_cfd_1m", "DIA": "dia_1m", "DJX_IV": "dow_implied_vol_1m"}[sym]
        files = sorted(X.glob(f"dow_1m_part*/dow_1m/{sub}/*.parquet"))
        d = pd.concat([pd.read_parquet(f) for f in files])
        if d.index.tz is None:
            d.index = pd.to_datetime(d.index).tz_localize("UTC")
        d = d[["open", "high", "low", "close"]]
    else:
        raise KeyError(sym)
    d = _clip(d.astype("float64"))
    d.to_parquet(pq)
    return d


def implied_vol(idx: str) -> pd.Series:
    """1-min implied vol close (decimal) for SPX/NDX/RUT/DAX (to 2019-12) or DJX (to 2021-12)."""
    if idx == "DJX":
        return m1("DJX_IV")["close"]
    f = next(X.glob(f"{idx}_implied_vol_1min_IS_*/*.csv"))
    pq = CACHE / f"{idx}_iv.parquet"
    if pq.exists():
        return pd.read_parquet(pq)["iv"]
    d = pd.read_csv(f, usecols=["time_utc", "iv_close"])
    d.index = pd.to_datetime(d.pop("time_utc")).dt.tz_localize("UTC")
    d = _clip(d.rename(columns={"iv_close": "iv"}))
    d.to_parquet(pq)
    return d["iv"]


def calendar(name: str) -> pd.DataFrame:
    f = next(X.glob(f"MACRO_*/{name}_IS_*.csv"))
    return pd.read_csv(f)
