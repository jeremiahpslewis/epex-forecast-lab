# P: monthly recalibration of the market curves (backtest, 2026-12-03)

**Question.** The control's supply shift drifted from about −2 GW to −8..−14 GW as gas rose from about 30 to 85–90
EUR/MWh (`SCARCITY_CURVES.md`). Does refitting the gas and import blocks each month on recent data fix the curves?

**Answer: no.** Recalibration removes most of the drift and forecasts 2026-12-03 far better. It makes ordinary days
clearly worse, and fails the criterion set in advance (HELD MAE not worse than the control's).

The ablation shows the drift itself was harmless. A constant offset in the shift is absorbed by the 7-day level.
What matters for the forecast is the slope of the curves. A steeper curve catches spikes and amplifies every level
error on ordinary days.

Script: `lab/market/recal_bt.py` (protocol in its docstring, about 5 s). Frame and scoring are the same as in
`scarcity_bt.py`.

## Protocol

- **When the blocks are refitted:** at the start of each month from 2025-12 to 2026-12.
- **On what:** the W days before that month, with W = 90 (main) and 180 (robustness).
- **Gas block:** cost factor, must-run share and responsive share, fitted to the observed gas output.
- **Import block:** level and slope, fitted to the observed net imports.
- **Everything else** is as in `marketmodel.PARAMETERS`.
- **Use of the month's curve:** it is used both for the shift history and for clearing the day.
- **Forecast:** the core forecast with the published residual load.
- **Scoring:** HELD (343 days) and EXT (24 days), against the control.

## Results (MAE in ct/kWh)

| variant | HELD | vs control [95%] | HELD tight q.h. | EXT (12-03 excluded) | 2026-12-03 mean / MAE |
|---|---|---|---|---|---|
| control | 1.824 | | 10.89 | 4.08 (3.43) | 39.8 / 19.03 |
| recalibrated, 90 d | 2.719 | +0.894 [+0.612, +1.177] | 8.78 | 6.17 (6.01) | 54.2 / 9.70 |
| recalibrated, 180 d | 3.023 | +1.199 [+0.712, +1.686] | 9.97 | 7.52 (7.47) | 58.8 / 8.66 |

2026-12-03: actual mean 55.8 ct/kWh. Recalibration is worse than the control in every HELD month. The gap is largest
in September and October 2026: 3.99 and 4.98 against 2.30 and 2.48.

**Drift of the mean shift.**

| | control | recalibrated, 90 d |
|---|---|---|
| 2026-11 | −8.5 GW | −2.9 GW |
| 2026-12 | −13.8 GW | −5.8 GW |
| correlation of the monthly mean with gas | −0.67 | −0.46 |

**Refitted parameters (90 d).**
- **Gas cost factor:** 0.86–1.10, against 1.37 in the control. Gas plant is cheaper relative to the cost index than
  the original fit assumed.
- **Gas must-run share:** 0.05–0.13.
- **Import slope:** 5.2–9.9 GW per unit of p/L, against 15.1. This is the important change: the curves become steeper.

## Ablation (exploratory, after the result above)

Refits on 90 days, with parts held at the control's values:

| refitted | HELD vs control | 2026-12-03 mean / MAE | mean shift 2026-09..12 (GW) |
|---|---|---|---|
| gas block only | +0.081 [+0.036, +0.126] | 42.0 / 17.14 | −8.5, −7.9, −8.9, −16.9 |
| gas block and import level (slope kept) | identical forecasts to the line above | 42.0 / 17.14 | −4.9, −3.6, −3.9, −10.7 |
| import level and slope only | +0.464 [+0.293, +0.634] | 49.7 / 12.02 | −6.7, −4.5, −2.4, −2.7 |

**Reading:**
- **Refitting the import level** moves the mean shift by several GW but changes no forecast at all. The drift was
  never the cause of the error.
- **Refitting the slope** produces both the gain on 12-03 and the loss on ordinary days.
- **The gas refit** costs a little on its own.
- **Why the quantity fits come out steeper.** Regressing net imports on the price is attenuated by noise and by the
  endogeneity of both, so the slope comes out low. The control's slope of 15.1 comes from the joint fit to prices.
  For forecasting, it behaves as the right amount of damping for the size of the level errors.

## What follows

This and `SCARCITY_CURVES.md` show the same trade-off from two sides. The forecast's price response to a GW of
level error is set by the slope of the curves. The level is only known to about ±5 GW a day ahead (the daily mean
shift has an SD of 4.8 GW). A curve steep enough to produce a spike therefore also turns ordinary level errors into
large price errors.

Two routes remain:

1. **Make the level better on the days that matter.** Forecast the shift from drivers instead of the last week's
   mean: the neighbours' residual loads and wind before the gate, and the live route's Timestral shift forecast.
   With a smaller level error, a steeper curve costs less. The test is to rerun the recalibrated (steeper) curves
   with the live route's Timestral shift forecast, on stored days.
2. **Make the slope depend on the state.** Steep only when the day is tight by measures known before the gate (record
   residual load, low regional wind), and the control's slope otherwise. This is a regime model and needs its trigger
   fixed in advance. The tapered top in `SCARCITY_CURVES.md` was a version of it with the knee in the wrong place.

The correction to `SCARCITY_CURVES.md`: its section "The real problem: the curves have drifted with the gas price"
named the drift as the cause. The ablation here shows that the drift is absorbed by the level. The cause is the
slope and level-error trade-off above.
