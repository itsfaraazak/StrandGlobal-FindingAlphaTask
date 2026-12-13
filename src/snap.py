"""Price snapshots at local clock times from the firm's 1-min bars (DST-aware, no look-ahead).

Price at local time T = close of the bar that STARTS at T-1min (it closes at T).
If that bar is missing we take the last bar closing within `tol` before T; else NaN.
"""
import numpy as np
import pandas as pd

import strand

TZ = {"US500": "America/New_York", "US100": "America/New_York", "US2000": "America/New_York",
      "US30": "America/New_York", "DIA": "America/New_York", "DE40": "Europe/Berlin",
      "AUS200": "Australia/Sydney"}


def close_series(sym: str) -> pd.Series:
    """Tradable price path: each bar's close stamped at its END, plus each bar's open stamped at its
    START (the open is known at the start). Where both exist, the earlier bar's close wins."""
    d = strand.m1(sym)
    c = d["close"].copy()
    c.index = c.index + pd.Timedelta(minutes=1)
    o = d["open"][~d.index.isin(c.index)]
    return pd.concat([c, o]).sort_index()


def snapshots(sym: str, times: list[str], tz: str | None = None, tol: str = "3min") -> pd.DataFrame:
    tz = tz or TZ.get(sym, "America/New_York")
    c = close_series(sym)
    days = pd.Index(sorted(set(c.index.tz_convert(tz).normalize().tz_localize(None))))
    days = days[days.dayofweek < 5]
    out = {}
    for t in times:
        hh, mm = map(int, t.split(":"))
        st = (days + pd.Timedelta(hours=hh, minutes=mm)).tz_localize(tz).tz_convert("UTC")
        idx = c.index.searchsorted(st, side="right") - 1
        vals = c.values[idx.clip(0)]
        age = st.values - c.index.values[idx.clip(0)]
        ok = (idx >= 0) & (age <= pd.Timedelta(tol).to_timedelta64())
        out[t] = pd.Series(np.where(ok, vals, np.nan), index=days)
    return pd.DataFrame(out)


def lr(a: pd.Series, b: pd.Series) -> pd.Series:
    """log return a->b in bp."""
    return np.log(b / a) * 1e4
