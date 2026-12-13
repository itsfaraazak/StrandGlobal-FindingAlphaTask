"""Shared research harness. Every strategy script imports this so data rules, costs, folds and
metrics are identical across ideas.

Run everything with the project venv:   .venv/bin/python strategies/<name>/strategy.py

DATA RULE (firm): only 2016-01-01 .. 2021-12-31. Loaders below clip to that window.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import strand  # noqa: E402  firm 1-min data + calendars
from snap import close_series, lr, snapshots  # noqa: E402  DST-aware clock-time snapshots

START, END = pd.Timestamp("2016-01-01"), pd.Timestamp("2021-12-31")

# --------------------------------------------------------------------------------------------
# Costs: Hugo's table, bp PER CROSS (you pay it on entry AND exit). columns: median, mean, p90
# --------------------------------------------------------------------------------------------
SPREAD = {
    "US500": (0.45, 0.45, 0.45), "US30": (0.48, 0.64, 0.85), "USDJPY": (0.69, 0.79, 1.14),
    "Gold": (0.85, 0.94, 1.02), "GBPUSD": (0.76, 0.99, 1.38), "EURJPY": (0.98, 1.09, 1.15),
    "USDCAD": (0.84, 1.05, 1.18), "EURUSD": (0.91, 1.00, 1.09), "US100": (0.95, 1.15, 1.16),
    "GBPJPY": (0.96, 1.16, 1.64), "EURGBP": (1.19, 1.31, 1.55), "USDCHF": (1.31, 1.55, 1.79),
    "AUDUSD": (1.66, 1.96, 2.12), "AUS200": (2.72, 2.72, 2.72), "US2000": (3.08, 3.12, 3.16),
    "DE40": (3.38, 3.40, 3.45), "USOil": (4.30, 4.30, 4.30), "UKOil": (4.65, 4.87, 5.64),
    "UK100": (6.89, 6.90, 6.91),
}
ALIASES = {"DIA": "US30", "XAUUSD": "Gold"}
_COL = {"median": 0, "mean": 1, "p90": 2}


def rt_cost(sym: str, basis: str = "median", slip: float = 0.0) -> float:
    """Round-trip cost in bp = 2 x (spread per cross + slippage per cross).
    basis 'median' is the firm's convention; report 'p90' with slip=0.25 as the stress case."""
    s = SPREAD[ALIASES.get(sym, sym)][_COL[basis]]
    return 2 * (s + slip)


# Overnight financing, bp per day held through the daily rollover (broker sheet 2026-12-10).
# negative = you pay. Indices charge 3x on Friday, FX/metals 3x on Wednesday.
SWAP = {  # (long, short, triple_day)
    "US500": (-2.62, 0.24, "Fri"), "US30": (-2.62, 0.24, "Fri"), "US100": (-2.62, 0.24, "Fri"),
    "US2000": (-2.62, 0.24, "Fri"), "DE40": (-2.03, -0.12, "Fri"), "AUS200": (-2.93, 0.40, "Fri"),
    "USDJPY": (0.42, -1.30, "Wed"), "EURUSD": (-0.82, 0.18, "Wed"), "GBPUSD": (-0.32, -0.36, "Wed"),
    "AUDUSD": (-0.34, -0.82, "Wed"), "USDCAD": (0.16, -0.85, "Wed"), "EURJPY": (0.21, -0.72, "Wed"),
    "EURGBP": (-0.94, 0.11, "Wed"), "Gold": (-1.96, 0.85, "Wed"),
}

# --------------------------------------------------------------------------------------------
# Data catalogue (firm data unless noted)
# --------------------------------------------------------------------------------------------
INDEX_CFDS = ["US500", "US100", "US2000", "US30", "DE40", "AUS200"]  # 1-min trades, cash hours mostly
FX = ["EURUSD", "GBPUSD", "AUDUSD", "USDCAD", "USDJPY", "EURJPY", "EURGBP"]  # 1-min mids, 24h
OTHER = {"DIA": "Dow ETF trades 09:30-16:15 NY, 2016-2021", "DJX_IV": "Dow 30d implied vol 1-min, 2016-2021"}


def m1(sym: str) -> pd.DataFrame:
    """1-min OHLC bars, UTC index = bar START (firm data)."""
    return strand.m1(sym)


def implied_vol(idx: str) -> pd.Series:
    """1-min implied vol (decimal). SPX/NDX/RUT/DAX end 2019-12; DJX runs to 2021-12."""
    return strand.implied_vol(idx)


def calendar(name: str) -> pd.DataFrame:
    """'expiries_and_period_ends' | 'fomc_meetings' | 'holidays_early_closes' |
    'treasury_nominal_yields_daily' | 'treasury_real_yields_daily'"""
    return strand.calendar(name)


def strand_file(pattern: str) -> Path:
    """Locate any extracted firm file, e.g. strand_file('CBOE_*/VIX_daily*.csv')."""
    hits = sorted(strand.X.glob(pattern))
    if not hits:
        raise FileNotFoundError(pattern)
    return hits[0]


# --------------------------------------------------------------------------------------------
# Cross-validation: 5 blocked folds by year, purged + embargoed
# --------------------------------------------------------------------------------------------
FOLD_YEARS = [2017, 2018, 2019, 2020, 2021]  # data before 2017 joins the 2017 block


def fold_of(dates) -> np.ndarray:
    y = pd.DatetimeIndex(dates).year.values
    return np.clip(y, 2017, 2021)


def blocked_folds(dates, embargo_days: int = 5, horizon_days: int = 0):
    """Yield (fold_year, train_mask, test_mask). Train = all other folds minus an embargo of
    `embargo_days + horizon_days` calendar days either side of the test block (purges labels that
    overlap the test period). Never shuffles."""
    d = pd.DatetimeIndex(dates)
    f = fold_of(d)
    gap = pd.Timedelta(days=embargo_days + horizon_days)
    for y in FOLD_YEARS:
        test = f == y
        lo, hi = d[test].min() - gap, d[test].max() + gap
        train = (~test) & ((d < lo) | (d > hi))
        yield y, train, test


def walk_forward(dates, embargo_days: int = 5, min_train_years: int = 1):
    """Expanding window: train strictly before each test year (minus embargo)."""
    d = pd.DatetimeIndex(dates)
    f = fold_of(d)
    for y in FOLD_YEARS:
        test = f == y
        train = d < (d[test].min() - pd.Timedelta(days=embargo_days))
        if train.sum() and (d[train].max() - d[train].min()).days >= 365 * min_train_years - 30:
            yield y, train, test


# --------------------------------------------------------------------------------------------
# Metrics
# --------------------------------------------------------------------------------------------
def to_daily(pnl_by_time: pd.Series) -> pd.Series:
    """Sum P&L (bp of capital) per business day and fill non-trading days with 0, 2016-12..2021-12."""
    s = pnl_by_time.copy()
    idx = pd.DatetimeIndex(s.index)
    if idx.tz is not None:
        idx = idx.tz_convert("America/New_York").tz_localize(None)
    s.index = idx.normalize()
    s = s.groupby(level=0).sum()
    days = pd.bdate_range(max(s.index.min(), pd.Timestamp("2016-11-01")), "2021-12-31")
    return s.reindex(days, fill_value=0.0)


def perf(daily_bp: pd.Series) -> dict:
    """Sharpe (ann. sqrt 252), annual return bp, max drawdown bp, Calmar. Additive bp P&L."""
    d = daily_bp.fillna(0.0)
    eq = d.cumsum()
    dd = float((eq - eq.cummax()).min())
    yrs = len(d) / 252
    ann = float(d.sum() / yrs)
    sd = d.std()
    return dict(sharpe=float(d.mean() / sd * np.sqrt(252)) if sd > 0 else float("nan"),
                ann_bp=ann, vol_bp=float(sd * np.sqrt(252)), maxdd_bp=dd,
                calmar=float(ann / -dd) if dd < 0 else float("inf"))


def perf_by_year(daily_bp: pd.Series) -> dict:
    return {int(y): perf(s) for y, s in daily_bp.groupby(daily_bp.index.year) if len(s) > 20}


def oos_regression_stats(y, yhat) -> dict:
    y, yhat = np.asarray(y, float), np.asarray(yhat, float)
    ok = np.isfinite(y) & np.isfinite(yhat)
    y, yhat = y[ok], yhat[ok]
    return dict(n=int(len(y)), oos_r2=float(1 - np.sum((y - yhat) ** 2) / np.sum(y ** 2)),
                ic=float(stats.spearmanr(yhat, y).correlation), hit=float(np.mean(np.sign(yhat) == np.sign(y))))


def deflated_sharpe(returns, n_trials: int) -> dict:
    """Bailey & Lopez de Prado (2014). `returns` = per-period strategy returns (non-zero periods
    or daily). Returns DSR = P(true SR > expected max SR of n_trials null strategies)."""
    r = np.asarray(returns, float)
    r = r[np.isfinite(r)]
    T = len(r)
    sr = r.mean() / r.std(ddof=1)
    g3, g4 = stats.skew(r), stats.kurtosis(r, fisher=False)
    em = 0.5772156649
    sr0 = np.sqrt(1 / (T - 1)) * ((1 - em) * stats.norm.ppf(1 - 1 / n_trials) + em * stats.norm.ppf(1 - 1 / (n_trials * np.e)))
    den = np.sqrt(max(1e-12, 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2))
    return dict(T=T, sr_per_period=float(sr), sr0=float(sr0), dsr=float(stats.norm.cdf((sr - sr0) * np.sqrt(T - 1) / den)),
                psr0=float(stats.norm.cdf(sr * np.sqrt(T - 1) / den)), n_trials=int(n_trials))


def save_results(folder: Path, res: dict) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    json.dump(res, open(folder / "results.json", "w"), indent=1, default=lambda o: float(o) if np.isscalar(o) else str(o))
