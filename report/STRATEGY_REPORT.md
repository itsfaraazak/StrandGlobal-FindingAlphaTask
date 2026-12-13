# Month-End London Fix USD Reversal
::subtitle Faraaz Ali Khan
::meta Date | 13 December 2026
::meta Data | Firm 1-minute data, December 2016 to December 2021.
::meta Instruments | EURUSD, GBPUSD, AUDUSD, USDCAD, USDJPY
::meta Holding period | 42 minutes at most, 12 events a year, never held overnight

::summary
On the last business day of each month, foreign owners of US equities reset their currency hedges at the WM/R 4pm London fix. The size and direction of that flow follow from one public number known before the trade, the US stock market's month-to-date return, and the dollar reverses the fix-time pressure over the next 40 minutes. Trading that reversal in five USD pairs from 16:03 to 16:45 London earns an out-of-sample Sharpe of 1.20 and Calmar of 2.08.

**Main risks.** At stress cost the Sharpe falls to 0.75 and the Calmar to 0.85. The best five month-ends supply about 60% of P&L. Entering one minute late cuts the Sharpe to 0.83. The deflated Sharpe is 0.55.

Code on GitHub: https://github.com/itsfaraazak/StrandGlobal-FindingAlphaTask
::end

Table 1. Headline results, 5-fold out-of-sample cross-validation (bp of capital at 1x gross exposure)

| Metric | Firm cost | Stress cost |
|---|---|---|
| Sharpe ratio | **1.20** | 0.75 |
| Calmar ratio | **2.08** | 0.85 |
| Annual return / volatility, bp | 27.8 / 23.1 | 16.5 / 21.9 |
| Maximum drawdown, bp | -13.4 | -19.3 |
| Walk-forward Sharpe / Calmar (trained on past data only) | 1.12 / 1.90 | |
| Deflated Sharpe (249 variants in this family) | 0.55 | 0.10 |

::note Firm cost: round trip = 2 × median quoted spread per cross (1.84 bp per trade on average). Stress cost: 2 × (90th-percentile spread + 0.25 bp slippage), 3.16 bp per trade. Both cases charge the same trades.

## 1. Economic Reasoning

**Thesis.** Overseas pension funds, insurers and currency-hedged index funds own trillions of dollars of US equities and hedge part of the dollar exposure with one-month FX forwards. Hedged benchmarks and most hedge-ratio mandates reset that hedge at the WM/R 4pm London fix on the last business day of the month. When US stocks rise during the month the hedge is too small, so hedgers sell dollars at the fix; when stocks fall they buy dollars back. They trade because it's month-end, whatever the price. Hedgers pay for immediacy at the benchmark rate, and the dealers who absorb the flow unwind it over the next half hour. We provide liquidity after the print: long USD after up-months, short USD after down-months. The other side of our trade is the hedger and the dealer warehousing its flow.

The data show each step of this mechanism (five-pair basket, 61 month-ends):

- **Into the fix** (15:55 to 16:00) the dollar moves against the equity sign by 2.0 bp (t = 2.3). **After the fix** (16:00 to 16:15) it reverses by 4.6 bp (t = 5.7), with the same sign in every year.
- **Dose-response.** By tercile of the absolute US500 month-to-date return, the reversal is 1.8, 5.4 and 7.9 bp per pair.
- **Placebo.** The same trade earns 0.15 bp (t = 0.9) on the 1,219 other days, and 0.5 bp (t = 0.8) on the day before month-end.

![Figure 1. Each dot is one month-end. The dollar's move after the fix lines up with the US stock market's month-to-date return, which is known before the trade.](fig_mechanism.png)

**Durability.** I expect this to keep working for a few reasons:

- **Structural constraint.** Hedged benchmarks are defined on the month-end WM/R rate. A hedger who trades elsewhere takes tracking error, so the flow has to hit this window.
- **Capacity limit.** Twelve events a year of about 40 minutes and a few bp each is too small and lumpy for bank balance sheets, but suits a small, levered book.
- **Persistence.** Foreign investors held about $13.7 trillion of US equities in June 2021, up from $9.2 trillion a year earlier (US Treasury, 2022). The effect was documented by Melvin and Prins (2015) and appears in every year of our sample. The fix window was widened to five minutes in February 2015 (FSB, 2014), which spread the pressure out without removing it.
- **What would end it.** Hedgers moving to algorithmic execution over a longer window, lower hedge ratios, or a major data release landing at 16:00.

## 2. Model Construction

- **Model.** Pooled least-squares regression through the origin, *predicted USD move = β × x*, fitted jointly on the five pairs. Regression suits the problem because the theory predicts a linear dose-response (hedge flow is proportional to the change in the value of holdings), and 61 independent events are far too few for machine learning. There is no intercept: no equity move means no hedge flow.
- **Target.** The USD log return in bp (positive = dollar up) from **16:03 to 16:30 London** on the last US business day of the month. 16:03 is the first full minute after the fix window (15:57:30 to 16:02:30), so the trade never competes with the fix calculation.
- **Feature.** *x* = US500 log return in bp from the previous month-end 16:00 New York close to **10:55 New York** on the event day (15:55 London, or 14:55 when US and UK daylight saving differ). Both prices are firm one-minute bars stamped before the decision, and the feature is fixed at least eight minutes before entry, so there is no look-ahead.
- **Build.** Log returns, with no other preprocessing. The model is kept simple instead of regularised: one parameter, zero intercept, pooled across pairs. No hyperparameters are optimised: the entry time follows from the fix rules, the trade filter from cost, the stop from training-fold volatility and the exit from a fixed schedule.

## 3. In-Sample Evaluation and Trade Rules

**Fit (December 2016 to December 2021).** β = 1.29 bp of dollar move per 100 bp of US500 month-to-date return (t = 5.6, standard errors clustered by month-end). R² against a zero forecast is 0.23 and the Spearman information coefficient is 0.42. β is stable when any one year is left out, ranging from 1.18 to 1.45 across the training folds.

Table 2. Trade rules, fixed before any out-of-sample test

| Rule | Setting |
|---|---|
| Direction | Buy USD after up-months, sell USD after down-months (sign of β·x) |
| Trade filter | Trade a pair only if the predicted move exceeds that pair's round-trip cost at the firm's median convention |
| Entry | 16:03 London, market order |
| Exit and maximum holding | Seven equal slices at 16:15, 16:20 … 16:45 London; at most 42 minutes; no time extensions |
| Take-profit | None: the edge is an average, and a take-profit would cut the profitable tail |
| Stop-loss | 4 standard deviations of the training-fold move (about 48 bp), checked on one-minute closes |
| Volatility filter | None: the cost filter already removes months with small flows |
| Sizing | Equal notional per pair; 1x gross capital split over five pairs |
| Overnight | Never: flat by 16:45, before the 22:00 London rollover, so no swap is paid |

β and the stop width are estimated inside each training fold. The entry time, exit window, zero intercept and cost filter were fixed before the final cross-validation but with knowledge of the 2016-21 data.

## 4. 5-Fold Out-of-Sample Statistics

Blocked cross-validation with one block per calendar year (December 2016 joins 2017), purged and embargoed by one month on each side of the test block, with no shuffling (López de Prado, 2018). Each fold's β is fitted on the other four years. Positions last at most 42 minutes, so no test label overlaps a training label. R² is measured against a zero forecast.

Table 3. Out-of-sample prediction statistics by test fold

| Test fold | Pair-observations | OOS R² | IC | Hit rate | Pair-trades |
|---|---|---|---|---|---|
| Dec 2016 + 2017 | 65 | 0.230 | 0.379 | 62% | 30 |
| 2018 | 60 | 0.020 | 0.397 | 55% | 49 |
| 2019 | 60 | 0.072 | 0.110 | 70% | 54 |
| 2020 | 60 | 0.288 | 0.619 | 60% | 50 |
| 2021 | 60 | 0.206 | 0.499 | 82% | 43 |
| **Average of folds** | | **0.163** | **0.401** | **66%** | **45** |
| **Pooled** | **305** | **0.212** | **0.407** | **66%** | **226** |

The information coefficient is positive in every fold. 2018 and 2019 are the weak years: they had the most trades but the lowest payoff per trade, because predicted moves cleared the cost filter more often than they paid.

## 5. 5-Fold Out-of-Sample Backtest

Frozen model and pre-specified trade rules, with no re-tuning between folds. The quoted spread is paid on each cross at entry and exit, and execution is at one-minute FX midpoints plus cost. Positions are never held overnight, so no financing applies.

Table 4. Out-of-sample backtest by test fold (bp of capital at 1x gross exposure)

| Test fold | Sharpe, firm cost | Annual return, bp | Max drawdown, bp | Calmar | Sharpe, stress cost |
|---|---|---|---|---|---|
| Dec 2016 + 2017 | 1.90 | 23.5 | -0.9 | 25.0 | 1.52 |
| 2018 | 0.63 | 13.2 | -10.9 | 1.21 | 0.03 |
| 2019 | 0.30 | 4.1 | -9.1 | 0.45 | -0.70 |
| 2020 | 1.49 | 52.3 | -13.4 | 3.90 | 1.19 |
| 2021 | 1.77 | 46.3 | -3.5 | 13.3 | 1.47 |
| **All folds** | **1.20** | **27.8** | **-13.4** | **2.08** | **0.75** |

![Figure 2. Cumulative out-of-sample P&L in bp of capital at 1x gross exposure. Both lines charge the same trades.](fig_equity.png)

Table 5. Required outputs

| Output | Result |
|---|---|
| Sharpe / maximum drawdown | 1.20 / -13.4 bp at firm cost; 0.75 / -19.3 bp at stress cost |
| Turnover | About 43 pair-trades a year over 12 events (8.6x capital a year at 1x gross); in the market about 8 hours a year |
| Average cost per trade | 1.84 bp round trip at firm cost; 3.16 bp at stress cost |
| Gross / net edge per trade | 5.1 / 3.2 bp at firm cost |
| Breakeven cost | About 5 bp round trip, 2.8x the firm's median spreads. Calmar falls below 1.5 once costs are about 35% above the firm convention |
| Capacity | Not yet sourced. The fix window trades very large size, so the binding limit is likely the broker's CFD size limits; to be confirmed with the broker |
| Correlation | -0.05 with US500 daily returns; unrelated to the BTC mean-reversion book |
| Leverage | 28 bp a year at 1x gross. About 10x gross during the 42-minute window reaches 300 bp a year; the worst month-end in the sample (October 2018, -9.6 bp at 1x) would then have cost about 1% of capital |

## 6. Research Integrity

**Variants tested.** 249 variants of this strategy were tested before reaching the final model. The deflated Sharpe ratio (Bailey and López de Prado, 2014), computed on the 50 event days with at least one trade, is 0.55 at firm cost and 0.10 at stress cost.

The headline Sharpe is not statistically significant after correcting for every variant run. What supports the edge is the mechanism, the placebo tests and how stable β is across folds. The 2022+ hold-out will settle it.

**Disclosures: decisions made after seeing the data**

1. The best 5 of 61 month-ends supply about 60% of P&L (93% at stress cost); without them the Sharpe is 0.81.
2. Entry timing matters: entering at 16:04 gives a Sharpe of 0.83 and at 16:05 gives 0.78. Costs +50% give 0.90.
3. USDJPY is the weakest pair (+1.2 bp per trade at firm cost, -0.2 bp at stress cost) but stays in because the pooled model was pre-specified.
4. Spreads just after the fix may be wider than quoted averages. The stress case guards against this (Sharpe 0.75, Calmar 0.85).

::pagebreak

## References

Bailey, D. H. and López de Prado, M. (2014). The deflated Sharpe ratio: correcting for selection bias, backtest overfitting and non-normality. *Journal of Portfolio Management*, 40(5), 94-107. (SSRN)

Financial Stability Board (2014). *Foreign Exchange Benchmarks: Final Report*. Basel, 30 September 2014. (FSB, RBA speech)

López de Prado, M. (2018). *Advances in Financial Machine Learning*. Hoboken, NJ: Wiley.

Melvin, M. and Prins, J. (2015). Equity hedging and exchange rates at the London 4 p.m. fix. *Journal of Financial Markets*, 22, 50-72. (RePEc)

US Department of the Treasury (2022). *Foreign Portfolio Holdings of U.S. Securities as of June 30, 2021*. Washington, DC, April 2022. (Treasury)


## Appendix A. Frozen rule for the 2022+ hold-out

Stored in `strategies/month_end_fix/frozen_rule.json`; cross-validated, this exact rule gives Sharpe 1.20 and Calmar 2.08 at firm cost.

| Item | Value |
|---|---|
| Signal x | US500 log return, previous month-end 16:00 New York close to 10:55 New York on the last US business day |
| Model | Predicted USD move = 0.01293 × x (bp per bp; pooled, no intercept, fitted on all 2016-12 to 2021-12 events) |
| Trade filter | Trade a pair when the absolute US500 month-to-date return exceeds 141 bp (EURUSD), 118 (GBPUSD), 257 (AUDUSD), 130 (USDCAD) or 107 (USDJPY) |
| Execution | Enter 16:03 London; exit in seven equal slices at 16:15, 16:20 … 16:45; stop at 48 bp adverse |

## Appendix B. Next tests

1. Run the frozen rule above, unchanged, once on 2022+ data.
2. One extension: the reversal appeared to continue from 16:30 to 21:00 London (+3.4 bp, t = 2.0). Test it once on 2022+ data rather than mining it further in-sample.
3. Execution study: measure real fills and spreads at 16:03 on three live month-ends at small size. Whether this trade works depends mostly on cost.

## Appendix C. Code guide

Code on GitHub: https://github.com/itsfaraazak/StrandGlobal-FindingAlphaTask

| File | Purpose |
|---|---|
| `strategies/month_end_fix/readable_strategy.py` | Start here: the whole strategy in one commented file. Reproduces every number in this report |
| `src/common.py` | Shared harness: data-window rule, firm cost table, purged folds, walk-forward, metrics, deflated Sharpe |
| `src/strand.py`, `src/snap.py`, `src/load.py` | Data loaders for firm one-minute data, clock-time prices and clock-corrected HistData |
| `src/build_report_docx.py` | Builds this document from `report/STRATEGY_REPORT.md` |
