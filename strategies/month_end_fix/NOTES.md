# Month-end WM/R fix USD reversal — notes

## Thesis
Foreign holders of US equities hedge their USD exposure with forwards that reset at the WM/R 4pm
London fix on the last business day of the month (hedged benchmarks use that rate). After an up-month
in US stocks they are under-hedged and sell USD into the fix; after a down-month they buy it. That
price-insensitive flow pushes USD against the month's equity return at the fix, and the price
pressure reverses after the fix window closes. We take the other side after the window.
Counterparty: the hedger, who pays for immediacy at the benchmark rate, and the dealer who warehouses it.

## Frozen hold-out rule (2026-12-13; implemented in readable_strategy.py; parameters in frozen_rule.json)
- Events: last US business day of each month.
- Feature x: US500 log return (bp) from the previous month-end 16:00 NY close to 10:55 NY on the event day.
- Model: pooled least squares through the origin over EURUSD, GBPUSD, AUDUSD, USDCAD, USDJPY;
  target = USD move (sign so + = USD up) 16:03 -> 16:30 London. Fitted on 2016-12..2021-12:
  beta = 0.01293 bp per bp.
- Trade pair p if |beta * x| > firm-median round-trip cost of p (EURUSD 1.82, GBPUSD 1.52,
  AUDUSD 3.32, USDCAD 1.68, USDJPY 1.38 bp). Direction sign(beta * x). Equal notional.
- Enter 16:03 London; close 1/7 at each of 16:15, 16:20 ... 16:45.
- Stop: 47.6 bp adverse on 1-min closes (4 x std of the 16:30 move); fill at the first close beyond it.
- Flat by 16:45, so no swap.

## Results (5-fold blocked CV, 2016-12..2021-12)
| | Sharpe | Calmar |
|---|---|---|
| Firm cost (median spread x2) | 1.20 | 2.08 |
| Stress cost (p90 + 0.25 bp, x2; same trades) | 0.75 | 0.85 |
| Walk-forward, firm cost | 1.12 | 1.90 |

OOS R2 0.21, IC 0.41; per-fold beta 1.18-1.45 bp per 100 bp.

## Trials and deflated Sharpe
Family: 249 trials. Programme: ~991 unique.
DSR (on the 50 event days with a trade) firm cost 0.90 / 0.55 / 0.35 at N = 20 / 249 / 991; stress cost
0.43 / 0.10 / 0.04. N = 20 is an assumed effective count, not derived.

## Disclosures (decisions made with knowledge of 2016-21 data)
1. Pre-registered model had an intercept; under the frozen-rule design it gives 0.88 / 0.65 (firm),
   0.43 / 0.27 (stress). The intercept was dropped after it drove losses in small-flow months.
2. Exit: a single 16:30 exit (1.40) was the best of 7; replaced by the 16:15-16:45 tranche schedule.
   The 16:03 entry was also chosen from a grid.
3. Concentration: top 5 of 61 events = ~60% of P&L (93% at stress cost); dropping them gives 0.81 / 0.62. Event-day
   correlation with US500 -0.31 (all days -0.05).
4. USDJPY: +1.2 bp per trade at firm cost, -0.2 bp at stress; kept because the pooled model was pre-specified.
5. Timing: entry at 16:04 gives 0.83 / 0.97 (stress 0.35 / 0.23), 16:05 gives 0.78 / 0.73; costs +50% give
   0.90 / 1.30; Calmar < 1.5 at ~+35% cost. Execution speed at 16:03 is critical.
6. Calendar: US last business day; 2020-08-31 was a UK bank holiday (WM/R still prints).
7. Fix-window spreads may exceed quoted averages; the stress case guards this and fails the bar.
8. Capacity not sourced; broker size limits expected to bind first.
