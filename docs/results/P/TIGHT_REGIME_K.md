# P: a stronger tight regime, the neighbour multiplier k (backtest, 2026-12-03)

**Question.** `HEADROOM_REGIME.md` found the regime too timid: on 2026-12-03 it closed only 4 of 16 ct/kWh, and on the
9 FIT days with the trigger on for more than a quarter of the day, the control's level error moved about five times as
much as the neighbour term. Does a larger neighbour effect inside the regime do better out of sample?

**Answer: no. The multiplier fails the criterion fixed in advance, on both HELD and EXT without 2026-12-03.** It helps on
the days that were genuinely and persistently tight, 2026-12-03 among them, and costs on the much more numerous days
when the trigger fires briefly and the control was already right. Small-sample throughout: k is chosen on 39 FIT days.

Script: `lab/market/tight_k_bt.py` (protocol in its docstring). Data are in scratch only.

## Design (fixed before scoring)

- **Trigger unchanged:** I = D − nb ≥ τ = 60.7 GW, as in `HEADROOM_REGIME.md`.
- **One parameter.** Inside the regime the supply term is k·nb, in the shift history and in the clearing; outside it,
  the control. With the 7-day-mean level this is the control plus k times the change of nb against the past week.
  k = 1 is the existing regime.
- **k chosen on FIT only**, from the grid 1, 1.5, 2, 3, 4, 5, 6, 8, by FIT MAE on the 39 days with a triggered quarter
  hour.
- **Information check.** FIT before 2025-10 uses the neighbours' residual loads as published, while HELD and EXT hold
  the series that are late at the gate at their mean. k is also chosen with the zones that have a late series (FR,
  NL, PL, CH, DK) held at their FIT mean, and that before-gate version is the primary.
- **Criterion** (as `HEADROOM_REGIME.md`, plus one line):
  - HELD upper 95% bound against the control no more than +0.05;
  - EXT better than the control;
  - EXT without 2026-12-03 not worse than the control;
  - HELD triggered quarter hours not worse than k = 1.
  - 2026-12-03 motivated the test, so it is reported but does not count as evidence for k.
- **No other variant scored on EXT.**

## Choice of k on FIT

MAE on the 39 triggered FIT days (control 3.519):

| k | 1 | 1.5 | 2 | 3 | 4 | 5 | 6 | 8 |
|---|---|---|---|---|---|---|---|---|
| neighbours as published | 3.318 | 3.255 | **3.226** | 3.253 | 3.453 | 3.789 | 4.198 | 5.212 |
| before-gate proxy | 3.347 | 3.279 | 3.230 | **3.185** | 3.223 | 3.377 | 3.621 | 4.306 |

- **Primary k = 3** (before-gate proxy); 2 as published. The profile is flat between 2 and 4.
- **Leave one day out:** k stays 3 except without 2024-12-11 or 2024-12-12, when it falls to 2. One episode sets it.
- **The +5 slope does not support a pure multiplier.** On the 9 FIT trigger-on days the level error is
  +8.6 (SE 7.2) + 5.1 (SE 2.4)·Δnb GW. The intercept is as large as the effect and imprecise. Part of what the slope
  measured is that those days were tight for other reasons, which a multiplier on Δnb cannot represent.
- **Sign:** in every triggered quarter hour of all three periods nb is below its past-week mean, so k always pushes
  the price up. No forecast reaches the clearing bounds; the highest HELD or EXT forecast is 73.6 ct/kWh at k = 3
  (58.7 at k = 1).

## Results (MAE in ct/kWh)

| | FIT (636 d) | HELD (343 d) | EXT (24 d) | EXT without 12-03 | HELD triggered q.h. |
|---|---|---|---|---|---|
| control | 1.598 | 1.824 | 4.075 | 3.425 | 3.21 |
| regime k = 1 | −0.012 [−0.030, +0.005] | −0.000 [−0.003, +0.002] | −0.187 [−0.768, +0.394] | 3.388 | 3.14 |
| **regime k = 3** | −0.016 [−0.069, +0.037] | **+0.014 [−0.001, +0.029]** | −0.321 [−2.154, +1.512] | **3.558** | **5.60** |
| regime k = 2 (as published) | −0.018 [−0.053, +0.017] | +0.005 [−0.002, +0.012] | −0.286 [−1.489, +0.917] | 3.443 | 4.04 |
| tight q.h., control → k = 1 → k = 3 | 12.40 → 11.44 → 9.98 | 10.89 → 10.63 → 10.75 | 14.33 → 11.31 → 8.74 | | |

2026-12-03 (not evidence): forecast mean 39.8 (control), 43.5 (k = 1), 51.2 (k = 3), against an actual 55.8; MAE
19.03, 15.40, 8.26.

**Criterion for k = 3:** the HELD bound holds (+0.029), and EXT is better in the mean. It fails on EXT without 2026-12-03
(3.558 against 3.425) and on HELD triggered quarter hours (5.60 against 3.14). k = 2 fails the same two lines, by less.

## Reading

- **Where k helps and where it costs.** Over the 21 HELD and EXT days with a triggered quarter hour, k = 3 beats k = 1
  on those quarter hours on 5 days. Four of them had a price far above the control, and three of those were long
  triggers (2026-12-03, 2025-12-03, 2026-01-20; the fourth, 2026-03-04, triggered briefly). On most of the other 16
  days the trigger fires for a few quarter hours, the control was already close, and k = 3 overshoots by several
  ct/kWh. Brief, shallow triggers make up most of the HELD and EXT trigger-on days.
- **What this says about the mechanism.** The large effect on tight FIT days is not a fixed multiple of the neighbour
  term. It looks like a property of persistent, deep regional tightness, which this index flags only together with many
  short episodes that are not scarce. A sharper signal of the depth of tightness is needed, not a larger coefficient.
- **Hypothesis for later, formed after seeing HELD and EXT, so not testable on them:** scale the regime's strength with
  the depth or duration of I above τ within the day. Testing it would need new out-of-sample days.
- **The outage term (next step 4 of `HEADROOM_REGIME.md`)** is the before-gate quantity most likely to separate deep
  tightness from brief tightness, because available capacity was low on the long episodes.

## Decision

k = 1 stays. The regime of `HEADROOM_REGIME.md` remains the candidate for a live shadow, subject to the
publication-timing log. The multiplier is not carried forward.
