# P: scarcity at the top of the market model's curves (backtest, 2026-12-03)

**Question.** The market route did not foresee the 2026-12-03 spike (`docs/results/S/SPIKE_2026-12-03.md`). Three
changes at the top of its curves were proposed:

1. net imports that level off at a ceiling, lower when the neighbours' residual loads are high;
2. gas plant output refitted to what is observed;
3. demand that falls as the price rises above a threshold.

Do they help the forecast?

**Answer: no, not in this form.** No variant beats the current curves on the held-out year. Round 2's variant
(below) gets the tight hours a little better but every other day worse.

> **Correction (2026-12-03, after `RECAL_CURVES.md`).** The section on drift below names the drift of the supply shift
> as the real problem. The recalibration backtest and its ablation show that a constant drift is absorbed by the 7-day
> level and changes no forecast. The binding constraint is the trade-off between the slope of the curves and the
> level error. The drift section is kept as written.

Scripts: `lab/market/scarcity_bt.py` (protocol in its docstring; runs in about 20 s) and `lab/market/scarcity_ext.py`
(the frame for 2026-11-09..12-03). Data are in scratch only.

## Protocol

- **Inputs.** The market route's slim inputs, as in `marketroute.py`: demand is the published residual load minus 8 GW;
  carbon is fixed at 75 EUR/t; the gas price is lagged two days.
- **Forecast.** The route's core forecast without Timestral. For day D, the supply-shift level is the mean shift of
  the 7 days before D. The market is then cleared with D's published residual load. Every variant uses the same
  residual load, so the comparison isolates the curves.
- **Periods.** Every parameter is fitted on FIT, 2024-03-01..2025-11-30 (636 days). Scoring is on HELD,
  2025-12-01..2026-11-08 (343 days), and on EXT, 2026-11-09..12-03 (24 days, neighbours' residual loads not
  available, set to their means).
- **Score.** MAE in ct/kWh. The difference to the control has a 95% interval over 7-day blocks. "Tight" quarter hours
  are those with price above twice the gas cost index.

**Round 1 (as proposed).**
- **Imports:** a bounded import block over the whole price range, fitted to net imports.
- **Gas:** gas output refitted.
- **Demand:** a saturating demand response, chosen by a grid on FIT.
- **Weighting:** both block fits give each part of the price range equal weight. Unweighted, the ordinary hours set an
  import ceiling of 23 GW.

**Round 2 (after round 1 failed on FIT and HELD).**
- **Imports:** the control's import line up to 1.5 times the gas cost index, bending smoothly towards a ceiling above
  it. The ceiling was fitted on FIT: 9.25 GW, minus 0.24 GW per GW of neighbour effect.
- **Demand:** an open-ended response of 4 GW per unit of price-to-cost ratio above 2.
- **Selection:** both chosen by FIT MAE over 18 settings.
- **Caveat:** HELD had already been looked at in round 1, so round 2 is one level more exploratory than round 1.

## Results

| variant | FIT MAE | HELD MAE | HELD vs control [95%] | HELD tight q.h. | EXT MAE (12-03 excluded) | 2024-12-12 MAE | 2026-12-03 mean / MAE |
|---|---|---|---|---|---|---|---|
| control (current curves) | 1.598 | 1.824 | | 10.89 | 4.08 (3.43) | 22.90 | 39.8 / 19.03 |
| round 2: taper + demand response | 1.562 | 1.925 | +0.100 [+0.011, +0.190] | 10.38 | 6.24 (5.75) | 19.85 | 73.3 / 17.53 |
| round 2 taper alone | 3.557 | 6.871 | +5.05 [+2.38, +7.72] | 163 | 54.7 | 103.7 | 306.8 / 251.0 |
| 1 bounded imports | 5.581 | 10.626 | +8.80 [+5.39, +12.22] | 184 | 61.0 | 119.8 | 307.4 / 251.6 |
| 2 gas refitted | 1.591 | 1.915 | +0.090 [+0.049, +0.131] | 9.81 | 4.62 | 22.05 | 41.9 / 18.06 |
| 1+2 | 5.320 | 11.347 | +9.52 [+5.82, +13.22] | 186 | 63.0 | 135.4 | 305.0 / 249.2 |
| 1+2+3 (round 1) | 2.554 | 3.729 | +1.91 [+0.84, +2.97] | 37.2 | 32.7 | 18.35 | 272.0 / 216.2 |

2026-12-03 itself: actual mean 55.8 ct/kWh, maximum 99.4. 2024-12-12 lies inside FIT.

**What the variants show:**
- **Bounded imports without demand response run the price into the auction cap.** This happens on a few quarter
  hours, which then dominate the error. The day's shift level is uncertain by several GW (SD of the daily mean 4.8
  GW). Near the ceiling, supply no longer rises, so a few GW of level error take the price to the cap. The control's
  unbounded import line is what keeps its forecasts stable: every level error is absorbed at a moderate price.
- **The bounded block fits the observed imports better,** with mean absolute error 3.54 GW against 4.84, and 1.86
  against 23.1 in tight hours. It is also twice as steep as the control in the ordinary price range. That alone makes
  every ordinary day worse (round 1).
- **Refitting the gas block hardly changes it.** The fitted maximum is 13.9 GW against 13.6. The 16–19 GW observed in
  scarcity hours cannot be reached at the cost the curves assign to gas plant, and the refit is slightly worse on
  HELD.
- **Round 2 overshoots in the high-gas regime.** It is better on FIT and on 2024-12-12 (19.85 against 22.90). On HELD
  it is worse, mostly in October and November 2026 (October 3.31 against 2.48), and on EXT it is worse by 1.8. On
  2026-12-03 it forecasts a mean of 73.3 against an actual 55.8: the miss changes sign rather than shrinking.

## The real problem: the curves have drifted with the gas price

The control's mean supply shift per month (GW, negative means less supply than the curves say at the observed price):

| | 2025-09..2026-02 | 2026-03..04 | 2026-06..07 | 2026-08 | 2026-09..11 | 2026-12 (3 days) |
|---|---|---|---|---|---|---|
| gas (EUR/MWh) | 29–36 | 47–51 | 45–52 | 61 | 76–92 | 86 |
| mean shift (GW) | −4.5 to +1.4 | +1.2 to +1.5 | −7.8 to −9.2 | −12.1 | −8.4 to −9.3 | −13.8 |

The curves were fitted on March 2024 to November 2025, when gas cost about 30–35 EUR/MWh. At today's 85–90, they
place gas plant cost (1.37 × the cost index, about 260 EUR/MWh) above most observed prices. Yet 15–19 GW of gas plant
runs, much of it combined heat and power that runs whatever the price. The shift absorbs 8–14 GW of this misfit.

The day-to-day level forecast copes, but the shape of the curves near any knee is in the wrong place. A scarcity top
added to curves that are 10 GW out of calibration lands at the wrong residual load. That is what round 2 does on
2026-12-03 and in October.

## Consequences

1. **Recalibrate before reshaping.** Re-estimate the curves on recent data, for example by refitting the gas cost and
   the share of gas output that runs whatever the price (heat-bound CHP) on a rolling window that includes the
   high-gas months. Only then revisit the scarcity top. Within the core forecast, a recalibration should first show
   that the shift no longer drifts with the gas price.
2. **Forecast the shift level on tight days from the right drivers.** The level comes from the last 7 days, but on a
   day like 12-03 the region is tight while the past week was not. Neighbours' residual loads and wind before the
   gate (the full model's neighbour term, absent in the live route) are the candidate drivers.
3. **Read these results as tests of the core forecast.** The live route forecasts the shift with Timestral and is
   blended with two other members. Nothing here was tested in that setting, and none of these variants is a candidate
   for it as it stands.
