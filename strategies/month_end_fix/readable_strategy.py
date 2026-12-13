"""
MONTH-END LONDON FIX: USD REVERSAL — the whole strategy in one readable file.
==========================================================================

THE IDEA (plain English)
------------------------
Foreign pension funds and insurers own lots of US stocks and hedge the dollar risk with FX forwards.
Their benchmarks reset that hedge at the "WM/R 4pm London fix" on the last business day of every
month. If US stocks went UP this month, their US holdings are worth more dollars, so the hedge is
too small: they must SELL extra dollars at the fix. If stocks went DOWN, they BUY dollars back.

That selling or buying happens at one fixed time whatever the price, so it pushes the dollar away
from "fair value" for a few minutes. Once the fix is over the push fades and the dollar drifts back.
We trade that drift back:

    stocks up this month   -> dollar was pushed DOWN at 4pm  -> BUY dollars at 16:03, sell by 16:45
    stocks down this month -> dollar was pushed UP at 4pm    -> SELL dollars at 16:03, buy back by 16:45

Pairs traded: EURUSD, GBPUSD, AUDUSD, USDCAD, USDJPY (we trade "the dollar" against each).

HOW TO RUN
----------
    .venv/bin/python strategies/month_end_fix/readable_strategy.py
It prints the results and writes results.json, daily_pnl.csv and frozen_rule.json next to this file.

HONESTY NOTE (read NOTES.md for the full list)
----------------------------------------------
Only beta and the stop width are fitted, and only on training years. The design choices below were
made with knowledge of the 2016-21 data: the 16:03 entry, the 16:15-16:45 exit window, dropping the
intercept, and using one beta fitted on the 16:30 move. They are counted in the trial total and
disclosed. Only the firm's untouched 2022+ data can confirm the edge.

DATA RULE: only 2016-2021 data is used (the firm keeps 2022+ hidden to test us).
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))
import common as C  # noqa: E402  shared loaders, costs, metrics

# -------------------------------------------------------------------------------------------------
# 0. SETTINGS
# -------------------------------------------------------------------------------------------------
PAIRS = ["EURUSD", "GBPUSD", "AUDUSD", "USDCAD", "USDJPY"]
USD_SIGN = {"EURUSD": -1, "GBPUSD": -1, "AUDUSD": -1, "USDCAD": +1, "USDJPY": +1}
# EURUSD going UP means the dollar went DOWN, so we flip its sign to always measure "the dollar".

ENTRY = "16:03"   # London time. The fix is computed over 15:57:30-16:02:30, so we enter just after.
EXITS = ["16:15", "16:20", "16:25", "16:30", "16:35", "16:40", "16:45"]
# One trade decision per pair per month-end; the position is then closed in 7 equal slices, one at
# each exit time (so we are not betting on one lucky exit minute).
FIT_EXIT = "16:30"  # beta and stop width are estimated on the 16:03 -> 16:30 move
STOP_K = 4.0        # emergency stop: 4 x the training-period standard deviation of that move
N_TRIALS_FAMILY, N_TRIALS_PROGRAMME = 249, 991  # variants tried: this strategy / whole research programme

FIRM_COST = {p: C.rt_cost(p, "median") for p in PAIRS}            # firm convention: quoted spread x2
STRESS_COST = {p: C.rt_cost(p, "p90", 0.25) for p in PAIRS}       # p90 spread + 0.25 bp slip, x2


# -------------------------------------------------------------------------------------------------
# 1. WHICH DAYS? The last US business day of every month, Dec-2016 .. Dec-2021 (61 days).
#    (2020-08-31 was a UK bank holiday; the WM/R fix still prints. Disclosed in NOTES.md.)
# -------------------------------------------------------------------------------------------------
def month_end_days() -> pd.DatetimeIndex:
    cal = C.calendar("expiries_and_period_ends")
    cal["date"] = pd.to_datetime(cal.date)
    d = cal[cal.kind.isin(["month_end", "quarter_end"]) & (cal.what == "US")].date
    return pd.DatetimeIndex(sorted(d[(d >= "2016-12-01") & (d < "2022-01-01")]))


# -------------------------------------------------------------------------------------------------
# 2. THE SIGNAL x: how much did US stocks move this month, measured BEFORE we trade?
#    US500 log return (bp) from the previous month-end close (16:00 New York) to 10:55 New York on
#    the event day. That is 15:55 London (8 minutes before entry) on most days, and 14:55 London on
#    the few days when US and UK clocks are out of step. Either way it is known before we trade.
# -------------------------------------------------------------------------------------------------
def us_stocks_month_to_date(days: pd.DatetimeIndex) -> pd.Series:
    snap = C.snapshots("US500", ["16:00", "10:55"])  # prices at those New York clock times
    out = {}
    for d in days:
        prev_closes = snap["16:00"][snap.index < d.replace(day=1)].dropna()
        if len(prev_closes) and d in snap.index and np.isfinite(snap.loc[d, "10:55"]):
            out[d] = C.lr(prev_closes.iloc[-1], snap.loc[d, "10:55"])  # bp
    return pd.Series(out)


# -------------------------------------------------------------------------------------------------
# 3. WHAT HAPPENED NEXT: for every (day, pair), the dollar's minute-by-minute move after 16:03 up to
#    16:45 (firm 1-minute FX midpoints; each minute's close is stamped at the minute's END).
# -------------------------------------------------------------------------------------------------
def london_time(day: pd.Timestamp, hhmm: str) -> pd.Timestamp:
    h, m = map(int, hhmm.split(":"))
    return (day + pd.Timedelta(hours=h, minutes=m)).tz_localize("Europe/London").tz_convert("UTC")


def build_events(days: pd.DatetimeIndex, x: pd.Series) -> pd.DataFrame:
    rows = []
    for pair in PAIRS:
        price = C.close_series(pair)
        for d in days:
            if d not in x.index:
                continue
            t0, t_end = london_time(d, ENTRY), london_time(d, EXITS[-1])
            window = price[(price.index >= t0 - pd.Timedelta(minutes=2)) & (price.index <= t_end)]
            before, after = window[window.index <= t0], window[window.index > t0]
            if before.empty or after.empty or after.index[-1] < t_end - pd.Timedelta(minutes=2):
                continue  # missing data: skip this pair on this day
            path = USD_SIGN[pair] * np.log(after / before.iloc[-1]) * 1e4  # USD move since entry, bp
            row = dict(date=d, pair=pair, x=x[d], path=path)
            for e in EXITS:  # move to each exit = last price at or before that exit time
                row[e] = path[path.index <= london_time(d, e)].iloc[-1]
            rows.append(row)
    ev = pd.DataFrame(rows)
    ev["fold"] = ev.date.dt.year.clip(lower=2017)  # Dec-2016 is grouped with 2017
    return ev


# -------------------------------------------------------------------------------------------------
# 4. THE MODEL: predicted dollar move (16:03 -> 16:30) = beta * x.
#    One number, beta, fitted by least squares through the origin, pooled across the 5 pairs, on
#    training years only. Why no intercept: with no stock move there is no hedge flow, so we expect
#    no edge. (This was decided after the with-intercept version was tested; see NOTES.md.)
# -------------------------------------------------------------------------------------------------
def fit(train: pd.DataFrame) -> tuple[float, float]:
    y = train[FIT_EXIT]
    beta = float((train.x * y).sum() / (train.x ** 2).sum())
    stop_bp = STOP_K * float(y.std())
    return beta, stop_bp


# -------------------------------------------------------------------------------------------------
# 5. TRADE RULES
#    - decide once per (day, pair): trade only if the predicted move beats the pair's round-trip cost
#      at the FIRM (median) convention. The same decisions are then charged at stress cost too, so
#      "stress" is the same strategy paying more, not a different strategy.
#    - direction = sign of the prediction (buy USD after up-months)
#    - close 1/7 of the position at each exit time; if the emergency stop is breached first, the
#      rest is closed at the first 1-minute close at or beyond the stop (can be worse than the stop)
#    - P&L in bp of that pair's notional, minus one round-trip cost
# -------------------------------------------------------------------------------------------------
def trade(test: pd.DataFrame, beta: float, stop_bp: float) -> pd.DataFrame:
    t = test.copy()
    t["pred"] = beta * t.x
    t["pos"] = np.where(t.pred.abs() > t.pair.map(FIRM_COST), np.sign(t.pred), 0.0)
    gross = []
    for _, r in t.iterrows():
        if r.pos == 0:
            gross.append(0.0)
            continue
        pnl = r.pos * r.path
        breach = pnl[pnl <= -stop_bp]
        slices = []
        for e in EXITS:
            t_exit = london_time(r.date, e)
            if len(breach) and breach.index[0] <= t_exit:
                slices.append(breach.iloc[0])          # stopped out before this slice's exit
            else:
                slices.append(r.pos * r[e])
        gross.append(float(np.mean(slices)))
    t["gross"] = gross
    t["net_firm"] = t.gross - t.pos.abs() * t.pair.map(FIRM_COST)
    t["net_stress"] = t.gross - t.pos.abs() * t.pair.map(STRESS_COST)
    return t


# -------------------------------------------------------------------------------------------------
# 6. CROSS-VALIDATION: 5 folds = test years 2017..2021. For each test year, fit on the OTHER years,
#    leaving a 1-month gap either side (no leakage across the border). Walk-forward: past years only.
# -------------------------------------------------------------------------------------------------
def cross_validate(ev: pd.DataFrame, walk_forward: bool = False) -> pd.DataFrame:
    out = []
    for year in C.FOLD_YEARS:
        test = ev[ev.fold == year]
        lo = test.date.min() - pd.DateOffset(months=1)
        hi = test.date.max() + pd.DateOffset(months=1)
        train = ev[ev.date < lo] if walk_forward else ev[(ev.fold != year) & ((ev.date < lo) | (ev.date > hi))]
        if len(train) < 50:
            continue
        beta, stop_bp = fit(train)
        out.append(trade(test, beta, stop_bp).assign(beta=beta, stop_bp=stop_bp))
    return pd.concat(out)


def daily_pnl(trades: pd.DataFrame, col: str, start="2016-12-01") -> pd.Series:
    """bp of capital per business day; 1x gross capital split equally over the 5 pairs."""
    per_day = trades.groupby("date")[col].sum() / len(PAIRS)
    return per_day.reindex(pd.bdate_range(start, "2021-12-31"), fill_value=0.0)


# -------------------------------------------------------------------------------------------------
# 7. RUN IT
# -------------------------------------------------------------------------------------------------
if __name__ == "__main__":
    days = month_end_days()
    x = us_stocks_month_to_date(days)
    ev = build_events(days, x)
    print(f"{len(days)} month-ends, {len(ev)} pair-events; US500 MTD ranges {x.min():.0f} to {x.max():.0f} bp")

    cv = cross_validate(ev)
    wf = cross_validate(ev, walk_forward=True)
    d_firm, d_stress = daily_pnl(cv, "net_firm"), daily_pnl(cv, "net_stress")
    d_wf = daily_pnl(wf, "net_firm", start=str(wf.date.min().date()))
    traded = cv[cv.pos != 0]

    res = dict(
        name="Month-end WM/R fix USD reversal (frozen hold-out rule)",
        cv_median=C.perf(d_firm), cv_stress=C.perf(d_stress), wf_median=C.perf(d_wf),
        oos_stats=C.oos_regression_stats(cv[FIT_EXIT], cv.pred),
        per_fold=[], trades_per_year=len(traded) / (len(d_firm) / 252),
        avg_cost_bp=traded.pair.map(FIRM_COST).mean(), avg_cost_stress_bp=traded.pair.map(STRESS_COST).mean(),
        gross_bp_per_trade=traded.gross.mean(), net_bp_per_trade=traded.net_firm.mean(),
        breakeven_cost_bp=traded.gross.mean(), hit=float((traded.gross > 0).mean()),
        n_trials=N_TRIALS_FAMILY, instruments=PAIRS, horizon="16:03 -> 16:15..16:45 London, 12 events/yr",
        thesis="Foreign equity-hedge rebalancing at the month-end WM/R 4pm fix pushes USD against the month's "
               "US equity return; the pressure reverses after the fix window.",
        capacity_note="Not sourced; broker size limits expected to bind first.", verdict="candidate",
    )
    for y in C.FOLD_YEARS:
        f, fd = cv[cv.fold == y], C.fold_of(d_firm.index) == y
        s = C.oos_regression_stats(f[FIT_EXIT], f.pred)
        res["per_fold"].append(dict(fold=y, oos_r2=s["oos_r2"], ic=s["ic"], hit=s["hit"], trades=int((f.pos != 0).sum()),
                                    beta=float(f.beta.iloc[0]), **{k: v for k, v in C.perf(d_firm[fd]).items()},
                                    sharpe_stress=C.perf(d_stress[fd])["sharpe"]))
    for label, d in [("median", d_firm), ("stress", d_stress)]:
        pe = d[d != 0].values
        res[f"dsr_{label}"] = {f"n{n}": C.deflated_sharpe(pe, n)["dsr"] for n in (20, N_TRIALS_FAMILY, N_TRIALS_PROGRAMME)}
    res["dsr"] = C.deflated_sharpe(d_firm[d_firm != 0].values, N_TRIALS_FAMILY)
    us = C.snapshots("US500", ["16:00"])["16:00"]
    res["corr_us500_daily"] = float(np.corrcoef(d_firm, C.lr(us.shift(1), us).reindex(d_firm.index).fillna(0))[0, 1])
    beta_all, stop_all = fit(ev)
    frozen = dict(beta_bp_per_bp=beta_all, stop_bp=stop_all, threshold="|beta*x| > firm median round-trip cost of the pair",
                  round_trip_cost_bp=FIRM_COST, entry=ENTRY + " London", exits=EXITS,
                  signal="US500 log return, previous month-end 16:00 NY close -> 10:55 NY on the last US business day",
                  min_abs_us500_mtd_bp_to_trade={p: FIRM_COST[p] / beta_all for p in PAIRS}, fitted_on="2016-12..2021-12")
    json.dump(frozen, open(HERE / "frozen_rule.json", "w"), indent=1)
    C.save_results(HERE, res)
    pd.DataFrame({"date": d_firm.index, "pnl_bp_median_cost": d_firm.values,
                  "pnl_bp_stress_cost": d_stress.values}).to_csv(HERE / "daily_pnl.csv", index=False)

    for label, k in [("FIRM COST (median spread x2)", "cv_median"), ("STRESS COST (p90 + 0.25bp, x2)", "cv_stress"),
                     ("WALK-FORWARD, firm cost", "wf_median")]:
        p = res[k]
        print(f"{label:32s} Sharpe {p['sharpe']:.2f} | Calmar {p['calmar']:.2f} | {p['ann_bp']:.1f} bp/yr | maxDD {p['maxdd_bp']:.1f} bp")
    print(f"pair-trades {len(traded)}, trades with positive gross P&L {res['hit']:.0%}, gross {res['gross_bp_per_trade']:.1f} bp, "
          f"net {res['net_bp_per_trade']:.1f} bp per trade (firm cost)")
    print("test-year Sharpe (firm / stress):", {f['fold']: (round(f['sharpe'], 2), round(f['sharpe_stress'], 2)) for f in res['per_fold']})
    print("beta per fold, bp per 100 bp of US500 MTD:", [round(f['beta'] * 100, 2) for f in res['per_fold']])
    print("deflated Sharpe:", {k: {a: round(b, 2) for a, b in res[k].items()} for k in ["dsr_median", "dsr_stress"]})
    print("frozen rule:", {k: (round(v, 5) if isinstance(v, float) else v) for k, v in frozen.items() if k in ("beta_bp_per_bp", "stop_bp")})
