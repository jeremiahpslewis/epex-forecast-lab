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
- **Sign:** in all 917 triggered quarter hours of the three periods nb is below its past-week mean, so k always pushes
  the price up. No forecast reaches the clearing bounds; the highest HELD or EXT forecast is 73.6 ct/kWh at k = 3
  (58.7 at k = 1).

## Results (MAE in ct/kWh)

| | FIT (636 d; nb as published) | HELD (343 d) | EXT (24 d) | EXT without 12-03 | HELD triggered q.h. |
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

- **Where k helps.** Over the 21 HELD and EXT days with a triggered quarter hour, k = 3 beats k = 1 on those quarter
  hours on 5 days and loses on 16. The days it wins are those where the forecast at k = 1 was still far below the actual
  (mean error 9.7 ct/kWh on the win days against 3.4 on the loss days). That is not known before the gate.
- **Post-hoc splits** (formed after seeing HELD and EXT, so descriptive only):
  - *Duration does not separate them.* Long triggers lose as well: 2025-12-05 (50 quarter hours) and 2026-11-10 (18).
  - *Depth separates them weakly.* Days with mean I − τ above the median: 3 wins of 10. Below the median: 2 of 11.
  - *Later days of a spell always lose.* All 4 days whose previous day also triggered got worse (mean −7.5 ct/kWh on
    the triggered quarter hours, against −2.8 on the others). The 7-day level already contains the previous day's
    shock, so a k-fold neighbour term counts part of it twice.
- **What this says about the mechanism.** The large slope on 9 tight FIT days does not transfer as a multiplier on
  Δnb. The regression's intercept is as large as its slope effect, so those days were tight for reasons the neighbour
  term does not carry. The index cannot tell which triggered days are such days.
- **Outages (next step 4 of `HEADROOM_REGIME.md`)** are the obvious before-gate candidate for that missing reason, and
  the reason to test them next. This backtest does not show that available capacity was low on the winning days; that
  was not checked.
- **The proxy over-corrects.** It holds whole zones at their mean, where HELD and EXT hold only the late series within
  them. The matching k lies between the two choices (2 and 3); both fail.
- **Timestral** was not run: the multiplier already fails in the core setting, where it is a linear correction.

## Decision

k = 1 stays. The regime of `HEADROOM_REGIME.md` remains the candidate for a live shadow, subject to the
publication-timing log. The multiplier is not carried forward.
