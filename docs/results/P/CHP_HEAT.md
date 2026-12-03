# P: heat-bound gas plant and the market curves (analysis and backtest, 2026-12-03)

**Question.** `RECAL_CURVES.md` and `SCARCITY_CURVES.md` found 15–19 GW of gas plant running in winter where the curves
price gas out. Agenda step 2 (`STRUCTURAL_AGENDA.md`): how much gas runs whatever the price, as a function of
temperature, and does modelling it improve the forecast?

**Answer.**
- **Heat-bound gas is large and depends strongly on temperature.** The market model's must-run of 1.55 GW fits summer
  only; in winter 4–9 GW more runs whatever the price.
- **The forecast does not improve.** A level that moves with heating degrees makes the core forecast slightly worse on
  FIT and HELD. The supply shift as a whole does not rise with cold on those periods. Only in November and December 2026
  does it.

Scripts: `lab/market/chp_heat.py` (gas output against temperature) and `lab/market/chp_core_bt.py` (core backtest).
Data are in scratch only:
- Energy-Charts gas output;
- the mean temperature of the app's 8 DE weather points;
- prices;
- THE gas.

## Gas output when gas is out of the money

Hours with price below the cost index L, where no gas plant covers fuel and carbon from the power price. Data:
2024-10-31..2026-12-03, 9,171 of 18,275 hours.

| temperature | hours | 10% | median | 90% (GW) |
|---|---|---|---|---|
| −5..0 °C | 97 | 8.5 | 10.4 | 11.7 |
| 0..5 °C | 1,421 | 4.3 | 7.4 | 11.1 |
| 5..10 °C | 2,925 | 2.3 | 4.6 | 7.8 |
| 10..15 °C | 2,346 | 1.4 | 2.6 | 5.5 |
| 15..20 °C | 2,033 | 1.1 | 1.8 | 3.9 |
| > 20 °C | 349 | 1.1 | 1.8 | 2.9 |

**Fits** (HDD = max(0, 15 − T)):
- **Median:** 1.69 + 0.435 · HDD GW (all data); 1.39 + 0.466 · HDD fitted on FIT only.
- **10th percentile:** 1.01 + 0.22 · HDD.
- **Market model:** gas must-run is 1.55 GW at every temperature.

**November and December 2026 are anomalous.** The median out-of-the-money gas output was 8.3 and 13.4 GW at a mean of
about 6 °C, about twice the temperature fit. Two explanations fit:
- plants pay less than THE day-ahead plus carbon (hedged or contracted gas), which matches the recalibrated gas cost
  factor of 0.86–1.10 · L;
- more gas runs for system reasons.

This is where the gas-supply question raised earlier would apply.

## Core backtest

Control curves, with the level from the mean shift of the 7 days before D and the published residual load.
- **Variant:** the level moves with temperature, `level + b · (HDD on D − mean HDD of the past 7 days)` per quarter
  hour.
- **Temperature:** archive temperatures, an upper bound on a forecast.

| | FIT (636 d) | HELD (343 d) | EXT (24 d) |
|---|---|---|---|
| control | 1.598 | 1.824 | 4.075 |
| b = 0.466 (fitted on FIT) | +0.026 [+0.014, +0.039] | +0.031 [+0.009, +0.053] | −0.110 [−0.200, −0.021] |
| b = 0.435 (all data) | +0.024 | +0.028 | −0.106 |
| slope of the 7-day-mean level error on the HDD change (GW per degree) | −0.09 (corr −0.04) | −0.27 (corr −0.10) | +1.36 (corr +0.42) |

## Reading

- **Why the shift does not follow gas output.** Colder days bring more heat-bound gas but also other changes:
  - higher heating load, already in the residual load;
  - colder neighbours exporting less;
  - more coal and lignite.

  On FIT and HELD these offset the gas, so the shift has no net temperature slope. A must-run block that moves with
  temperature therefore only adds error.
- **The exception is winter 2026.** In EXT the level error does move with cold, and the variant helps by 0.11. That is
  the same regime as the gas anomaly above. Twenty-four days are not enough to set a rule, but it marks winter 2026 as
  different from the training years.
- **For the structural model:** heat-bound CHP belongs on the supply side with temperature as its driver. It has to be
  estimated together with the temperature effects on demand and imports, not added on its own.

## Decision

Not supported as a change to the curves. The EXT result is recorded as a lead for winter-only analysis. It is not
adopted.
