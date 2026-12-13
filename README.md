# Month-End London Fix USD Reversal

On the last business day of each month, foreign holders of US equities reset their dollar hedges at the WM/R 4pm London fix. The size and direction of that flow follow from the US500 month-to-date return, and the dollar gives the move back over the next half hour. The strategy trades that reversal in EURUSD, GBPUSD, AUDUSD, USDCAD and USDJPY from 16:03 to 16:45 London.

Built on the firm's 2016-2021 in-sample data only. The rule for the 2022+ hold-out is frozen in `strategies/month_end_fix/frozen_rule.json`. The full write-up is `report/Strand_MonthEndFix_Report.docx`.

## Setup

Python 3.14 in a virtual environment:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Data

The data is not in the repo. Unzip the firm's in-sample files into `data/strand/x/`, keeping the folder names as they come. The strategy needs these seven:

```
data/strand/x/
├── US500_price_trades_1min_IS_2016-10_to_2021-12/US500_price_trades_1min_IS_2016-10_to_2021-12.csv
├── EURUSD_price_midpoint_1min_IS_2016-11_to_2021-12/EURUSD_price_midpoint_1min_IS_2016-11_to_2021-12.csv
├── GBPUSD_price_midpoint_1min_IS_2016-11_to_2021-12/GBPUSD_price_midpoint_1min_IS_2016-11_to_2021-12.csv
├── AUDUSD_price_midpoint_1min_IS_2016-11_to_2021-12/AUDUSD_price_midpoint_1min_IS_2016-11_to_2021-12.csv
├── USDJPY_price_midpoint_1min_IS_2016-11_to_2021-12/USDJPY_price_midpoint_1min_IS_2016-11_to_2021-12.csv
├── fx_prices_1min_USDCAD_IS_2016-11_to_2021-12/USDCAD_IS_2016-11_to_2021-12.csv
└── MACRO_treasury_yields_and_event_calendar_IS_2006-01_to_2021-12/expiries_and_period_ends_IS_2006-01_to_2021-12.csv
```

The paths are set in `src/strand.py`. On the first run the CSVs are cached as parquet in `data/strand/pq/`. Anything outside 2016-01-01 to 2021-12-31 is dropped on load.

## Run

```bash
.venv/bin/python strategies/month_end_fix/strategy.py
```

This runs the cross-validation and walk-forward, prints the per-fold results, and writes `results.json`, `daily_pnl.csv` and `frozen_rule.json` to `strategies/month_end_fix/`.

To rebuild the charts and the report:

```bash
.venv/bin/python src/report_charts.py
.venv/bin/python src/build_report_docx.py
```

The second command rebuilds the Word file from `report/STRATEGY_REPORT.md`, so it will overwrite any edits made directly in Word.

## Layout

| Path | What it is |
|---|---|
| `strategies/month_end_fix/readable_strategy.py` | The whole strategy in one commented file: event days, signal, model, trade rules, cross-validation |
| `strategies/month_end_fix/NOTES.md` | Thesis, frozen rule, results and caveats |
| `src/common.py` | Cost table, purged and embargoed folds, metrics, deflated Sharpe |
| `src/strand.py`, `src/snap.py` | Loaders for the firm's 1-minute data and clock-time snapshots |
| `src/report_charts.py`, `src/build_report_docx.py` | Rebuild the figures and the Word report |
| `results/events.csv` | Month-end events behind the mechanism chart |
| `report/` | The report and its figures |
