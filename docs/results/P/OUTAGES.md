# P: plant outages in the market model and in the tight regime (2026-12-03)

**Question.** `TIGHT_REGIME_K.md` found that the days where the tight regime fell short were tight for a reason the
neighbour term does not carry. Its regression on the 9 tight FIT days had an intercept of +8.6 GW (SE 7.2). Do
before-gate outage notices supply that reason? And, separately, does an outage term help the market model in general?

**Answer, tight regime: no.** Even with outages as finally reported, which includes information from after the gate,
the outage term changes the tight-regime forecast by less than 1% on the triggered FIT days. On the tight FIT days
there were fewer outages than in the week before, not more. HELD and EXT were not scored for this.

**Answer, outage term in general: no.** With the version of each notice in force at the gate, an outage term adds
nothing beyond a fixed change of the curve's shape: −0.003 [−0.012, +0.005] ct/kWh on FIT. That fails the criterion
fixed in advance, so HELD and EXT were not scored. The gain seen with the latest revisions (−0.022) came from
information published after the gate.

Scripts: `lab/market/outage_fetch.py` (ENTSO-E A80), `outage_build.py` (series), `outage_screen.py` (FIT screen).
Data are in scratch only; ENTSO-E per-unit data and per-period figures stay there, this note gives aggregates.

## Data

- **ENTSO-E A80** (unavailability of generation units), DE_LU, outage periods from 2024-02 to 2026-12. 292 requests
  in 7-day chunks, with paging, gave 15,372 fossil documents on 120 units. The bulk answer holds each document's
  latest version only.
- **Unavailable MW** per unit and quarter hour: the largest (nominal − available) over the documents in force, capped
  at the unit's nominal, summed by fuel (lignite, hard coal, gas).
- **Four series**, built before any scoring:
  - *latest*: every document in its latest version. Uses later knowledge (realised forced outages, revisions after
    the gate), so it is an upper bound on what was known at the gate.
  - *pregate*: only documents whose latest version was created before the gate (09:00 UTC on D−1, the live run
    time). No leakage, but documents revised later are dropped, so it is a lower bound.
  - *x variants*: 10 units outside the market fleet removed. These are units fully out in more than 60% of quarter
    hours, units `PIVOTAL.md` found non-operating, and the four network-reserve hard-coal plants it names. The rule
    was fixed before the controls below were run.
  - *gate*: each document in the version in force at the gate, from version histories (next section).
- **The earlier file `out/de_outage_hourly.parquet` is not used.** It dropped rows that share a creation time
  (`PIVOTAL.md`). Against PIVOTAL's gate-time reconstruction for 2026-09-08..11-07 it correlates only 0.44 in
  week-on-week change.

**Which series tracks gate-time knowledge?** Comparison with PIVOTAL's gate-time features, daily means of
unavailable capacity, 79 days in autumn 2026 (no prices involved):

| series | mean (gate-time 7.2 GW) | correlation | correlation of change against the past week |
|---|---|---|---|
| latest | 10.9 | 0.96 | 0.92 |
| latestx | 8.7 | 0.97 | 0.93 |
| pregate | 2.8 | 0.51 | 0.67 |
| pregatex | 1.6 | 0.53 | 0.71 |

`latestx` tracks the gate-time series closely in autumn 2026. Its level is 1.5 GW higher, which is mostly PIVOTAL's
fleet capping. The pre-gate lower bound loses most of the signal.

## Design of the FIT screen (fixed before running)

- **Outage term:** each fuel block of the curves is scaled by 1 − U_f / capacity_f, in the shift history and in the
  clearing. With the 7-day-mean level, only the change of U against the past week acts.
- **Variants:**
  - regime k = 1 with the outage term inside the regime (term over the whole frame, taken where the trigger fires,
    as for the neighbour term);
  - the outage term always on;
  - the trigger index with U added, I + U, with its threshold chosen by F1 on FIT as before.
- **Controls** for the always-on term:
  - availability held at its FIT mean per fuel (the curve's shape without timing);
  - U shifted four weeks earlier (a placebo).
- **FIT only.** HELD and EXT are not touched unless the gate-time step passes its own criterion (below).

## FIT screen results (MAE in ct/kWh)

| | latestx: 39 triggered days | latestx: all FIT | pregatex: all FIT |
|---|---|---|---|
| control | 3.519 | 1.598 | 1.598 |
| regime k = 1 | 3.318 | −0.012 [−0.030, +0.005] | −0.012 |
| regime k = 1 + outages in regime | 3.300 | −0.013 [−0.033, +0.006] | −0.013 |
| control + outages always | 3.543 | −0.045 [−0.064, −0.026] | −0.003 [−0.007, +0.001] |
| shape only (availability at FIT mean) | 3.591 | −0.023 [−0.047, +0.001] | −0.005 |
| placebo (U four weeks earlier) | 3.615 | −0.033 [−0.054, −0.011] | −0.002 |
| **outages always vs shape only** | | **−0.022 [−0.035, −0.010]** | +0.002 [−0.001, +0.005] |
| outages always vs placebo | | −0.013 [−0.023, −0.002] | −0.001 |

**Trigger.** F1 for price > 2 L on FIT: I alone 0.435; I + U 0.470 (latestx), 0.454 (pregatex). The gain with latestx
comes from recall at the cost of precision (0.42, against 0.65).

**Level error on the 9 tight FIT days** (GW, with the change against the past week):
- without outages: +8.6 (7.2) + 5.1 (2.4)·Δnb;
- with outages (latestx): +8.2 (7.6) + 3.5 (3.5)·Δnb + 3.2 (4.8)·ΔU.
- Mean ΔU on those days is −1.2 GW: fewer outages than in the week before.
- On the 627 other FIT days the slope on ΔU is −0.35 (0.10), where a working term would give about +1.

## Reading

- **Tight regime.** Outages do not explain the shortfall. The intercept does not shrink, and on the tight days
  outages were below their past-week level. The in-regime term changes the 39 triggered days by 0.02 ct/kWh, even
  with later knowledge. Plant was not unusually unavailable on the days the regime missed. What made those days tight
  is still not in the model: possibly imports beyond what the neighbours' residual loads show, demand, or bidding.
- **Outage term in general.** With `latestx`, the always-on term improves FIT MAE by 0.045 ct/kWh. About half of that
  is the curve's shape (availability below 1 on average steepens the curve). The other half is timing: −0.022
  [−0.035, −0.010] against the shape-only control and −0.013 [−0.023, −0.002] against the placebo.
  - That timing gain rests on data with leakage. With the lower bound it disappears.
  - The level regression points the wrong way (−0.35 on ΔU). The gain is not coming through a level shift that
    matches the outages one for one.
- **The gate fixed before the controls** was: fetch the version histories only if the always-on term beats the
  shape-only control on FIT with an interval excluding zero. It does with `latestx`, so the gate-time step follows.

## Gate-time step

- **Histories:** 5,917 documents were revised after the gate of a day they cover. The 1,002 that hold 90% of their
  MW-hours were fetched by mRID, with a 360-day window around each, because the API limits the window to a year.
  Four transient errors were retried. The other 10% count only when their latest version precedes the gate.
- **Series *gate*:** each document in the version in force at 09:00 UTC on D−1. With the 10 non-market units removed
  (*gatex*) it averages 6.5 GW on FIT, against 10.8 GW for `latestx`.
  - Against PIVOTAL's reconstruction for autumn 2026: correlation 0.96, week-on-week change 0.93, mean 6.1 GW against
    7.2.
  - Against `latestx` over the whole frame: correlation 0.89, week-on-week change only 0.79. The two differ most
    outside the autumn 2026 window that served as the check.
- **Criterion, fixed before the gate-time series existed:**
  - FIT: the always-on term with the gate series must beat the shape-only control with an interval excluding zero;
  - only then are HELD and EXT scored, once.

**FIT results with *gatex*** (MAE in ct/kWh; 39 triggered days | all FIT days):

| | triggered days | all FIT |
|---|---|---|
| control | 3.519 | 1.598 |
| regime k = 1 | 3.318 | −0.012 [−0.030, +0.005] |
| regime k = 1 + outages in regime | 3.290 | −0.014 [−0.034, +0.006] |
| control + outages always | 3.510 | −0.021 [−0.035, −0.008] |
| shape only (availability at FIT mean) | 3.554 | −0.018 [−0.031, −0.005] |
| placebo (U four weeks earlier) | 3.582 | −0.017 [−0.030, −0.004] |
| **outages always vs shape only** | | **−0.003 [−0.012, +0.005]** |
| outages always vs placebo | | −0.004 [−0.014, +0.005] |

Trigger F1 with I + U: 0.440, against 0.435 without outages.

Level error on the 9 tight FIT days: +6.4 (5.2) + 5.4 (1.8)·Δnb − 7.2 (2.6)·ΔU, with a mean ΔU of −0.4 GW. On the 627
other FIT days the slope on ΔU is −0.19 (0.12).

## Decision

- **The outage term fails its criterion.** What is known at the gate does not improve the forecast beyond the
  curve's shape, so HELD and EXT were not scored. The always-on term, the in-regime term and the trigger with outages
  are all dropped. This agrees with `PIVOTAL.md`, which found no gain from gate-known availability in the trees.
- **The gain with later knowledge was leakage.** About half of `latestx`'s timing gain came from notices revised or
  first published after the gate. Their effect is realised forced outages, which the forecast cannot see.
- **The shape effect is a separate finding.** Fuel blocks scaled by their average availability (−0.018 [−0.031,
  −0.005] on FIT) are a recalibration of the curves, not outage information. If pursued, it belongs with the curve
  fits (`RECAL_CURVES.md`) and needs its own pre-registered test on HELD. It has not been scored there.
- **Tight regime:** outages do not explain the days the regime missed. Plant was not more unavailable on them. With
  gate-time data, the slope on ΔU on the 9 tight FIT days is even negative (−7.2, SE 2.6): fewer notified outages
  went with a larger shortfall. That fits plant returning from maintenance ahead of an expected tight period, so
  notified availability follows the expected price. It is 9 days and post hoc, so this is a possibility, not a
  finding.
