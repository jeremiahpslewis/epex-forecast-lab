# P: market curves at average plant availability (backtest, 2026-12-03)

**Question.** `OUTAGES.md` found, on FIT only, that scaling each fuel block by its average availability improves the
core forecast (−0.018 [−0.031, −0.005] ct/kWh), independently of when outages happen. Does that hold on HELD and EXT?

**Answer: no.** It fails the criterion fixed before scoring:
- HELD changes by −0.006 [−0.033, +0.021], so the interval includes zero;
- EXT gets worse by +0.129 [−0.006, +0.264];
- EXT without 2026-12-03 gets worse, 3.425 → 3.574.

It is the same trade-off as in `RECAL_CURVES.md`: a slightly steeper curve helps in tight hours and amplifies level
errors elsewhere.

Script: `lab/market/shape_bt.py` (protocol in its docstring, seconds). Data are in scratch only.

## Design (fixed before scoring)

- **Variant:** each fuel block of the control curves (fitted on FIT) is scaled by a constant equal to its FIT-mean
  gate-time availability (`OUTAGES.md`, series *gatex*): lignite 0.895, hard coal 0.842, gas 0.918. The scaling applies
  in the shift history and in the clearing; everything else is the control's core forecast.
- **Scoring:** one variant, scored once on HELD and EXT against the control.
- **Criterion:**
  - HELD better with a 95% interval excluding zero;
  - EXT not worse;
  - EXT without 2026-12-03 not worse.
  - HELD has been scored many times for other variants in this series, so its result is exploratory.

## Results (MAE in ct/kWh)

| | FIT (636 d) | HELD (343 d) | EXT (24 d) | EXT without 12-03 |
|---|---|---|---|---|
| control | 1.598 | 1.824 | 4.075 | 3.425 |
| shape | 1.580 | 1.818 | 4.204 | 3.574 |
| difference | −0.018 [−0.031, −0.005] | **−0.006 [−0.033, +0.021]** | **+0.129 [−0.006, +0.264]** | |
| days better | 415 / 636 | 183 / 343 | 6 / 24 | |
| tight quarter hours | 12.40 → 12.03 | 10.89 → 10.39 | 14.33 → 13.85 | |

- **HELD by month** (shape minus control): December to February +0.03 to +0.09; March to September −0.02 to −0.08;
  October and November +0.12 and +0.09.
- **Slope of the price in demand at the forecast**, HELD median: 2.98 EUR/MWh per GW for the control, 3.16 for the shape
  variant (+6%).
- **2026-12-03:** forecast mean 39.8 (control) and 40.3 (shape), against an actual 55.8.

## Reading

- **What the variant does.** Lower availability means less fossil supply per unit of price, so the curve is about 6%
  steeper at the forecast point. That is the same lever as `RECAL_CURVES.md` and `SCARCITY_CURVES.md`, in a milder
  form. It helps in tight quarter hours in every period.
- **Why it fails.** It helps from spring to early autumn and costs in the winter months. A steeper curve turns any
  level error into more price error (`RECAL_CURVES.md`); whether the winter months are those with the larger level
  errors was not checked here. The monthly split was formed after scoring and is descriptive only.
- **What FIT showed.** The FIT gain was real on FIT but did not carry over. FIT is where the curve parameters were
  fitted, so a small reshaping that helps there is weak evidence.
- **Decision:** dropped. The lever "steeper curve" has now failed out of sample in three forms. It should come back only
  together with a smaller level error, which is what makes it expensive.
