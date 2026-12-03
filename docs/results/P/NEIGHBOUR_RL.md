# P: the neighbours' forecast residual loads in the market route (backtest, 2026-12-03)

**Question.** The live market route leaves the neighbours inside its supply shift. The full market model has a fitted
linear term for them (`marketmodel.neighbour_imports`): eight neighbours' day-ahead residual loads, standardised,
times a fixed effect on German net imports. Does adding that term to the curves improve the core forecast? In
particular, does it improve 2026-12-03, now that the neighbours' forecasts for 2026-11-09..12-03 have been fetched?

**Answer: not as a whole.**
- **Criterion:** fails. HELD is unchanged in the mean, but the interval is too wide to meet the bound. EXT gets worse
  by 0.35 (not significant).
- **Tight hours:** the term improves them in every period, and moves 2026-12-03 in the right direction. On that day
  the neighbours' forecasts take 10.5 GW off German imports, about two standard deviations below normal.
  - **Publication timing (checked afterwards).** Several neighbour series are not published by the gate: the FR, PL,
    CH and DK wind and solar forecasts, and the NL load forecast (`HEADROOM_REGIME.md`). Holding them at their mean,
    or lagging them a day, changes the 2026-12-03 forecast mean by at most 0.4 ct/kWh, so the result survives.
- **Ordinary days:** the term costs on them, most in EXT, where it is extrapolated far outside the range it was fitted
  on.

Scripts: `lab/market/nb_forecasts.py` (ENTSO-E fetch and build) and `lab/market/nb_core_bt.py` (backtest). Data are in
scratch only. ENTSO-E load forecasts are CC BY; the wind and solar forecasts are not on the CC BY list. Hence
aggregates only, no per-zone figures.

## Data

- **What is fetched:** ENTSO-E day-ahead total load forecast (A65) and day-ahead wind and solar forecast (A69) for FR,
  NL, BE, AT, PL, CZ, CH, DK1 and DK2, 2026-11-09..12-05. Residual load = load − wind − solar per zone, with
  DK = DK1 + DK2.
- **Check:** the same construction on 2025-10-01..2026-11-09 reproduces the frame's neighbour columns:
  - NL, AT, PL, CZ exactly;
  - FR, BE, CH, DK with correlations of 0.978–0.998 (hourly series interpolated).

  The frame's columns, used for FIT and HELD, are therefore the same day-ahead forecasts.
- **Neighbour term**, mean / SD by period (GW):

  | FIT | HELD | EXT | 2026-12-03 |
  |---|---|---|---|
  | 0.0 / 4.4 | −0.3 / 4.9 | −5.7 / 3.4 | −10.5 (mean) |

## Protocol

Fixed before scoring.

- **Variant:** the control curves, with `neighbour_imports(...)` added to supply. The coefficients are unchanged from
  the full model, whose fit covered the FIT period, so FIT is in-sample for them.
- **Forecast:** core forecast as in `scarcity_bt.forecast` (7-day-mean level, published DE residual load).
- **Criterion:**
  - on HELD, the upper 95% bound of the difference to the control must be no more than +0.05 ct/kWh;
  - EXT must be better than the control.
- **Status:** HELD has been scored many times in this series, so the HELD result is exploratory.

## Results (MAE in ct/kWh)

| | FIT (636 d) | HELD (343 d) | EXT (24 d) | EXT without 12-03 | 2026-12-03 mean / MAE |
|---|---|---|---|---|---|
| control | 1.598 | 1.824 | 4.075 | 3.425 | 39.8 / 19.03 |
| with neighbour term | 1.454 | 1.828 | 4.421 | 3.952 | 43.7 / 15.22 |
| difference [95%] | −0.144 [−0.205, −0.083] | +0.004 [−0.114, +0.122] | +0.346 [−0.240, +0.932] | | |
| tight quarter hours, control → term | 12.40 → 10.27 | 10.89 → 8.52 | 14.33 → 10.90 | | |

2026-12-03: actual mean 55.8 ct/kWh.

## Reading

- **The neighbours carry the tight-day signal.** In every period the term lowers the error in tight quarter hours by
  15–25%, and on 2026-12-03 it moves the forecast four of the sixteen missing ct/kWh in the right direction. This is
  the first input in this series of backtests that does so from information available before the gate (with the
  late series held at their mean).
- **It costs on ordinary days, especially in EXT.** In EXT the term averages −5.7 GW, against 0 ± 4.4 where it was
  fitted. A linear term that far outside its range moves the level on days that were not tight. The HELD interval is
  wide (±0.12) because the term changes many days a little in both directions.
- **What follows.** The neighbours belong in the model, but probably not as an unbounded linear term on every day:
  - **Regime trigger:** use the neighbour term in the headroom model (agenda section 3), so that a tight region and a
    high German residual load together switch the regime.
  - **Refit:** fit the coefficients on recent data, with the high-gas months.
  - **Live route:** test it with the live route's Timestral level. With the 7-day mean, a week that was already tight
    (EXT) absorbs part of the effect.

  Each is a new backtest with its own pre-set criterion. None is a change to the live route now.

## Decision

Not supported against the criterion set in advance; no change to the live route. The neighbours' day-ahead residual
loads are now available up to the gate and are the input to carry into the headroom model.
