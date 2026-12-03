# P: two-regime market forecast on a before-gate tightness index (backtest, 2026-12-03)

**Question.** Agenda step 4 (`STRUCTURAL_AGENDA.md`). `NEIGHBOUR_RL.md` found that the neighbours' forecast residual
loads help in tight hours but cost on ordinary days. Does applying the neighbour term only when a before-gate index
says the market is tight keep the gain and avoid the cost?

**Answer: yes, within the criterion fixed in advance, but the gain is small and not significant on 24 days.**
- **HELD:** unchanged, at −0.000 [−0.003, +0.002]. The trigger fires in 0.6% of quarter hours.
- **EXT:** better by 0.19 ct/kWh [−0.77, +0.39]. Without 2026-12-03 it is not worse (3.388 against 3.425).
- **2026-12-03:** the forecast mean goes from 39.8 to 43.5, against an actual 55.8.
- **Trigger quality:** in EXT it fires on tight hours with a precision of 0.94 and a recall of 0.63.
- **Level diagnostic:** the neighbour effect is weak on ordinary days and much stronger than its linear coefficient
  on tight days. That is the case for a regime model.

Script: `lab/market/headroom_bt.py` (protocol in its docstring). Data are in scratch only.

## Design (fixed before scoring)

- **Tightness index**, per quarter hour: I = D − nb (GW).
  - D is the published DE residual load minus 8 GW (the curves' demand).
  - nb is `marketmodel.neighbour_imports` of the neighbours' ENTSO-E day-ahead residual-load forecasts
    (`NEIGHBOUR_RL.md`).
- **Before-gate data only.** Fetched hours after the 2026-12-03 gate, the wind and solar forecasts of FR, PL, CH and DK
  and the NL load forecast were not yet out for D. ENTSO-E's deadline for day-ahead wind and solar is 18:00 on D−1,
  after the gate. These series are held at their mean, so only BE, AT, CZ and the remaining series move the index.
  - **Sensitivity in `NEIGHBOUR_RL.md`'s setting:** using them as published, lagged a day, or at their mean changes
    the 2026-12-03 forecast mean by at most 0.4 ct/kWh.
  - **FIT before 2025-10:** still uses the frame's columns, as published.
- **Outages are left out.** ENTSO-E notices exist, but available capacity as of each gate has not been built. This is
  a tightness index, not the agenda's headroom H.
- **Threshold:** chosen on FIT by classification. It is the τ that maximises F1 for "price > 2 L" over FIT quarter
  hours, from FIT quantiles 0.50–0.995. It is not chosen by forecast error.
  - Result: τ = 60.7 GW (FIT 99th percentile), with precision 0.65, recall 0.33 and F1 0.435 on FIT.
- **Regime forecast:** the control core forecast where I < τ, and the control plus the neighbour term where I ≥ τ.
  Both use the 7-day-mean level and the published DE residual load.
- **Criterion:**
  - HELD upper 95% bound no more than +0.05;
  - EXT better than the control;
  - EXT without 2026-12-03 not worse.
  - HELD has been scored many times in this series, so its result is exploratory.

## Results (MAE in ct/kWh)

| | FIT (636 d) | HELD (343 d) | EXT (24 d) | EXT without 12-03 |
|---|---|---|---|---|
| quarter hours triggered | 1.0% | 0.6% | 4.4% | |
| trigger precision / recall for price > 2 L | 0.65 / 0.33 | 0.51 / 0.20 | 0.94 / 0.63 | |
| control | 1.598 | 1.824 | 4.075 | 3.425 |
| neighbour term always | −0.143 [−0.205, −0.082] | −0.012 [−0.114, +0.090] | +0.276 [−0.238, +0.791] | 3.873 |
| **regime** | −0.012 [−0.030, +0.005] | **−0.000 [−0.003, +0.002]** | **−0.187 [−0.768, +0.394]** | **3.388** |
| tight q.h.: control / always / regime | 12.40 / 10.29 / 11.44 | 10.89 / 8.85 / 10.63 | 14.33 / 10.92 / 11.31 | |

**2026-12-03.** The trigger is on in 59% of quarter hours. The forecast mean is 39.8 for the control and 43.5 for the
regime, against an actual 55.8; MAE goes from 19.03 to 15.40.

**Level diagnostic.** Regression of the control core's daily level error (actual mean shift minus the 7-day mean) on
the change of the neighbour term against the past week. If the term is right, the slope is +1.

| | trigger off | trigger on (> 25% of the day's q.h.) |
|---|---|---|
| FIT | +0.25 (627 days, corr +0.14) | **+5.07 (9 days, corr +0.62)** |
| HELD | +0.27 (341 days, corr +0.13) | too few days |
| EXT | −1.25 (23 days, corr −0.41) | too few days |

## Reading

- **The regime does what it should.** It leaves ordinary days alone (HELD unchanged, EXT without 2026-12-03 slightly
  better) and acts on days the index flags as tight. In EXT those are mostly genuinely tight hours (precision 0.94).
- **Why "always on" failed.** On ordinary days the level error moves only a quarter as much as the neighbour term
  (slope +0.25). In EXT it even moves the opposite way (−1.25). On the few tight FIT days it moves five times as much.
  - The neighbours' effect on German supply is therefore strongly nonlinear: weak while the region has spare
    capacity, large once it does not.
  - A single linear coefficient is too large for ordinary days and far too small for tight ones.
- **The tight regime is still too timid.** On 2026-12-03 it closes only 4 of 16 ct/kWh. The slope of +5 on tight FIT
  days says the neighbour effect there is several times the linear coefficient.
  - Fitting that multiplier on 9 FIT days is a small-sample choice. It needs to be stated as such and checked on HELD
    tight days.
  - The natural form is the bounded import block of `SCARCITY_CURVES.md`, with the neighbour term setting the bound
    inside the tight regime only.
- **Size of the gain.** On these periods the trigger fires rarely (0.6–4.4% of quarter hours), so the effect on mean
  MAE is small. Its value is on the days that matter.

## Timestral level (`lab/market/headroom_ts_bt.py`)

The same regime, with the level from the live route's Timestral forecast instead of the 7-day mean.
- **Control:** route 1's Timestral control forecasts (`ROUTE1_TIMESTRAL.md`), on the same 196 days (every second HELD
  day and all of EXT).
- **Regime:** where I ≥ τ, a second Timestral forecast is used instead. Its shift history excludes the neighbour term,
  and it clears with the day's term.
- **Days rerun:** only 13 days have a triggered quarter hour; on every other day the regime equals the control.
- **Threshold and criterion:** τ is unchanged (60.7 GW), and the criterion is the same, fixed before scoring.

| | HELD (172 d) | EXT (24 d) | EXT without 12-03 | 2026-12-03 mean / MAE |
|---|---|---|---|---|
| quarter hours triggered | 0.9% | 4.6% | | 59% |
| trigger precision / recall | 0.59 / 0.29 | 0.94 / 0.63 | | |
| control, Timestral | 1.200 | 2.625 | 2.108 | 42.0 / 14.51 |
| **regime, Timestral** | **+0.000 [−0.002, +0.003]** | **−0.193 [−0.756, +0.370]** | **2.062** | **45.6 / 10.94** |
| tight q.h., control → regime | 6.11 → 6.14 | 13.45 → 10.58 | | |

2026-12-03: actual mean 55.8 ct/kWh.

**Reading:**
- **The criterion holds in the live route's setting too.** HELD is unchanged, EXT is better in the mean, and EXT
  without 2026-12-03 is better as well (2.108 → 2.062). The EXT gain is not significant on 24 days.
- **2026-12-03:** the regime takes the Timestral forecast from 42.0 to 45.6, closing 3.6 of the 13.8 ct/kWh it was
  missing; MAE goes from 14.5 to 10.9. This is the best forecast of that day so far from before-gate information
  without making ordinary days worse.
- **Tight EXT quarter hours:** the error falls by a fifth (13.45 → 10.58).
- **HELD tight hours:** unchanged. The trigger catches only 29% of them, and the ones it catches gain little. Tight
  hours in HELD are mostly not regional scarcity.

## Correction to the intervals (2026-12-03, evening)

`scarcity_bt.block_ci` returned the mean of 7-day block means as its point estimate. A short last block is then
over-weighted. EXT has 24 days (3 × 7 + 3), so the block of 2026-12-01..03 counted with weight 1/4, and 2026-12-03 about
twice. The point estimate is now the plain mean of the daily differences; the interval half-width is unchanged.
- **Unaffected:** HELD on 343 days (49 full blocks).
- **Corrected in this note and in TRIALS:** the EXT figures here and in `ROUTE1_TIMESTRAL.md`, `CHP_HEAT.md` and
  `NEIGHBOUR_RL.md`, and the 172-day HELD figures of route 1. For example, the regime's EXT gain was first reported as
  −0.333; it is −0.187.
- **Decisions:** none change.

## Decision and next steps

The regime passes its criterion in the core-forecast setting. Before any live shadow:

1. **Live route setting:** done (section above); the criterion holds.
2. **Publication timing.** Log at the 09:11 UTC run which neighbours' day-D forecasts are already on ENTSO-E. The live
   fetch has no ENTSO-E key today, so the live route would need one.
3. **Tight-regime strength:** done, fails (`TIGHT_REGIME_K.md`); k = 1 stays. Was: test a larger neighbour multiplier, with the
   multiplier fixed on FIT and labelled small-sample.
4. **Outages:** done, fails (`OUTAGES.md`): gate-known outages add nothing to the index or the regime. Was: build available capacity as of each gate from the A77/A80 notices and add it to the index, to make it
   the agenda's headroom H.
