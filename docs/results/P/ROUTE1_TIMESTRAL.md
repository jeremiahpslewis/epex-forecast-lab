# P: route 1, steeper curves with the Timestral shift forecast (backtest, 2026-12-03)

**Question.** `RECAL_CURVES.md` found that steeper, recalibrated curves catch spikes but turn the ±5 GW level error of
the 7-day-mean shift into large price errors on ordinary days. Route 1: if the shift level is forecast as the live
market route does it, with Timestral, is the level error small enough that the steeper curves pay off?

**Answer: no.**
- **Level error:** Timestral reduces it to an RMS of 2.0–2.8 GW, from about 4.8 GW.
- **Penalty for steeper curves:** it falls from +0.89 to +0.026 ct/kWh on the held-out days.
- **Gain:** there is none. On HELD the recalibrated curves are still slightly worse; on EXT they are better by an
  amount that is not significant.
- **2026-12-03:** still missed. The recalibrated curves give a mean of 43.2 against an actual 55.8 (MAE 13.4); the
  7-day-mean version gave 54.2.

Script: `lab/market/route1_bt.py` (protocol in its docstring). Data are in scratch only.

## Protocol

Fixed before any day was scored.

- **Curves:**
  - "control": `marketmodel.PARAMETERS`;
  - "recal90": `recal_bt.refit` on the 90 days before each month.
  - The month's curve is used both for the shift history and for clearing.
- **Shift forecast:** as `marketroute.py` does it:
  - Timestral-123M (revision 5a14728) on 8192 quarter hours of shift history;
  - published residual load − 8 GW as known covariate, weekday as categorical;
  - median.
- **Forecast origin:** day D is forecast from the end of D−1.
- **Residual load:** the published figure for D, the same for every variant.
- **Days:**
  - every second day of HELD (2025-12-01..2026-11-08): 172 days, run in thirds of under 20 minutes each;
  - every day of EXT (2026-11-09..12-03): 24 days.
- **Comparisons:** "core" rows are `recal_bt`'s 7-day-mean forecasts on the same days.
- **Score:** MAE in ct/kWh, with a 95% interval over 7-day blocks against the control with Timestral.

## Results

| variant | HELD MAE | vs Timestral control [95%] | HELD tight q.h. | EXT MAE (12-03 excluded) | vs control, EXT | 2026-12-03 mean / MAE |
|---|---|---|---|---|---|---|
| control, Timestral | 1.200 | | 6.11 | 2.625 (2.108) | | 42.0 / 14.51 |
| recal90, Timestral | 1.226 | +0.026 [+0.001, +0.052] | 6.32 | 2.562 (2.093) | −0.063 [−0.289, +0.163] | 43.2 / 13.37 |
| control, 7-day mean | 1.781 | +0.581 [+0.446, +0.717] | 8.30 | 4.075 (3.425) | +1.450 | 39.8 / 19.03 |
| recal90, 7-day mean | 2.650 | +1.450 [+1.062, +1.838] | 7.73 | 6.167 (6.013) | +3.542 | 54.2 / 9.70 |

2026-12-03: actual mean 55.8 ct/kWh. "Tight" quarter hours are those with price above twice the gas cost index.

**RMS of the daily mean shift error:**
- Timestral: 2.82 GW for control, 2.04 GW for recal90.
- 7-day mean: about 4.8 GW.

**By month (HELD):** recal90 with Timestral is within ±0.1 of the control in every month. It is better only in May
2026 (1.20 against 1.30) and November 2026 (1.76 against 1.79).

## Reading

- **Timestral is the main gain.** It lowers the core forecast's MAE by about a third (1.78 → 1.20 on these HELD
  days), confirming that the live route's level forecast is far better than a 7-day mean.
- **The slope penalty nearly vanishes, and so does the slope's benefit.** With a level error of 2–3 GW, the steeper
  curves cost almost nothing. But the spike-catching seen with the 7-day mean (12-03 MAE 9.70) does not survive either.
  Timestral's level on 12-03 follows the past, as the 7-day mean did. The recalibrated 7-day-mean forecast caught
  12-03 because its level was off in the right direction, not because it foresaw the spike.
- **Consequence:** neither a better level nor a steeper curve produces a forecast of a regional scarcity day. The
  information has to come from inputs that see the tightness before the gate:
  - neighbours' residual loads and flow-based capacities (`STRUCTURAL_AGENDA.md` section 2);
  - the storage response to the expected peak (`DEMAND_IV.md`);
  - the headroom regime (agenda section 3).

## Decision

Not supported as a change to the live route: no gain on HELD, and the EXT gain is within noise. The control curves
stay. Route 2 (a state-dependent slope triggered by before-gate tightness) is subsumed by the headroom model of the
structural agenda.
