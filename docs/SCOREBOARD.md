> Migrated from the fork at 489a6b8 (deleted 2026-12-02; provenance in `docs/MIGRATION.md`), `research/coupled-auction/io_min/team/SCOREBOARD.md`: verbatim, except that the fork session's scratch path is written `$SP`. Paths and commands inside refer to the fork's layout and scratch; `docs/MIGRATION.md` maps them to this repository. The 2026-12-03 row and the 2026-12-02 residual-load line come from the fork's later commit 9e670f4 (added 2026-12-02).

# Scoreboard (S keeps it). Last update: 2026-11-27 12:10 UTC

MAE in ct/kWh over 96 quarter hours, mean of daily MAE. Champion = faithful rerun at 37978d1, `--rl-variant base`,
strict vintage. Differences are candidate minus champion on the same days; intervals are paired circular 7-day block
bootstrap, two-sided 90%. "61" = local 2026-09-08..11-07 (post hoc: this window was already used for design, so a win
here is evidence, not proof). "fresh18" = 2026-11-09..11-26. The walk-forward sample (WF) does not exist yet.
Naive (same quarter hour one week earlier, `E/NAIVE.md`): 7.528 on the 61 days, 8.276 on fresh18. MAE relative to naive:
blend 0.219 (61) and 0.263 (fresh18); trees 0.237, Timestral 0.230, market route 0.249 (61).

## Targets and current best

| | Champion 61 | Target 61 | Best candidate 61 | Champion fresh18 | Best candidate fresh18 | WF |
|---|---|---|---|---|---|---|
| Trees | 1.787 | ≤ 1.61 | 1.693 (`matched` RL) -0.093 [-0.176,-0.010] | 2.205 | 2.217 (+0.012 [-0.102,+0.105]) | – |
| Timestral | 1.732 | ≤ 1.56 | 1.707 (`matched`) -0.025 [-0.047,-0.002] | 2.316 | 2.273 (-0.043 [-0.078,-0.014]) | – |
| Market route | 1.873 | ≤ 1.69 | 1.825 (`matched`) -0.048 [-0.072,-0.022] | 2.362 | 2.316 (-0.046 [-0.091,-0.003]) | – |
| Blend | 1.648 | ≤ 1.32 | 1.587 (`matched`) -0.061 [-0.102,-0.018] | 2.173 | 2.142 (-0.031 [-0.089,+0.017]) | – |
| Residual load, tree series (GW) | 2.56 | ≤ 2.30 | 2.29 (`matched`) -0.273 [-0.471,-0.086] | 2.45 | 2.15 | – |

Progress to target (61 days): trees 53% of the way, Timestral 15%, market route 26%, blend 19%, residual load 100%
(to be confirmed on WF). Pooled 79 days, blend: -0.054 [-0.091,-0.015].

## Candidates in screening (not on the board until confirmed)

| candidate | owner | evidence so far | status |
|---|---|---|---|
| `matched` RL | I / E | 61 days: blend -0.061 [-0.102,-0.018]; pooled 79: -0.054 [-0.091,-0.015] | candidate; live shadow |
| Timestral + neighbours' price history (nbpast) | C | 12 screen days: Timestral -0.055 (61 half), -0.107 (fresh half). **16 confirmation days (C014): Timestral 2.145 → 2.078, -0.067 [-0.148,+0.013], 9 of 16 days; blend -0.020 [-0.046,+0.005]; Sep -0.093, Oct +0.021, Nov -0.146** **Screen 3 (C017), 12 other days on `matched` RL: nbpast +0.090 [+0.033,+0.146] vs champion Timestral, 2 of 12 days; `matched` RL over the whole horizon +0.045 [+0.014,+0.077]** | not supported (mixed over 44 days: helps on big-miss days, hurts on calm days); dropped from the walk-forward wave |
| Trees trained on forecast-time rows (fclog) | P | fresh18: +0.162 [+0.010,+0.314]; 61 days: +0.099 [+0.005,+0.204] | dropped |
| Market route with consistent RL history (consist) | P | 6 fresh screen days: -0.370. **Confirmation (P012), 73 days vs a like-built control: +0.036 [-0.065,+0.134], 36 of 73 days; blend +0.002. Gain appears only with 40+ days of forecast-time log (-0.102 [-0.332,+0.160])** | dropped in this form; a full-length log is untested |
| Wind boosters on existing grid data | I | 7 variants, best -5% / -3% wind MAE at weekly refits; ranking not stable at daily refits | closed |
| Tree shift target (shiftl1) | P | fresh18 weekly screen -0.255; 61 days +0.074; daily fixed days +0.332 | dropped |
| Published TSO load on D | I | 4 days: blend +0.005 | parked |
| True RL (bound, not a forecast) | I | 9 days: blend -0.225 [-0.468,+0.068]; beyond `matched` -0.069 | bound |
| Weights, bias correction, stacking, similar-day member | S / C | about 150 variants, none better causally | closed |

## Champion status

- Champion: unchanged (frozen base). No promotion yet: `matched` has a 90% interval excluding 0 on the 61 days and
  pooled, is negative in all 3 available months (09: -0.027, 10: -0.085, 11: -0.063 on the 61; fresh 11: -0.031), but
  the rule needs the walk-forward months. Status: **candidate, live shadow**.

- **Caveat on `matched`.** Its gain, and the residual-load target it meets, are measured on strict-vintage weather
  (2-day-old on 74% of slots). Live weather is younger, and `matched` on live weather has no backtest. A
  strict-vintage walk-forward run would not settle that; the live residual-load log does. The Timestral candidate
  (neighbours' prices) does not depend on weather age.

## By window, blend (champion → `matched`)

| window (local) | 61: champion | 61: diff | fresh18: champion | fresh18: diff |
|---|---|---|---|---|
| 00-06 | 0.98 | +0.001 | 1.08 | -0.001 |
| 06-10 | 1.67 | -0.031 | 2.53 | -0.007 |
| 10-16 | 1.87 | -0.050 | 2.86 | -0.039 |
| 16-21 | 2.40 | -0.148 | 2.67 | +0.068 |
| 21-24 | 1.25 | -0.100 | 1.67 | -0.275 |

## Live forward test (from D = 2026-11-28)

Blend MAE in ct/kWh against the published day-ahead prices; scored with `E/score_live.py`. One day is noise (daily
blend MAE ranged from about 0.4 to 3.2 on the stored days); the table is a running record, not a ranking.

| D | naive (D-7) | app | team = champion config | `matched` shadow | team minus app | issued UTC | notes |
|---|---|---|---|---|---|---|---|
| 2026-11-28 (Sat) | 1.924 | 0.816 | 0.867 | 0.929 | +0.051 | 11-27 09:31 | grid weather stale (fetched 11-26 15:56 UTC, Open-Meteo 429); hashes in `E/live/2026-11-28.md` |
| 2026-11-29 (Sun) | 2.221 | 0.921 | 0.888 | 0.836 | −0.033 | 11-28 09:54 | all inputs from the 00:11 UTC snapshot (container restart, then Open-Meteo 429); hashes in `E/live/2026-11-29.md` |
| 2026-11-30 (Mon) | | | | | | — | not issued (work paused by the user) |
| 2026-12-01 (Tue) | 3.657 | 0.972 | 0.979 | 0.923 | +0.006 | 11-30 09:32 | inputs from the 00:15 UTC snapshot (morning fetch timed out; fixed since, 1d50abf); hashes in `E/live/2026-12-01.md` |
| 2026-12-02 (Wed) | 2.889 | 1.400 | 1.364 | 1.219 | −0.036 | 12-01 09:28 | fresh fetch, all weather from the Open-Meteo API; hashes in `E/live/2026-12-02.md` |
| 2026-12-03 (Thu) | 26.628 | 18.338 | 18.301 | 18.523 | −0.037 | 12-02 09:26 | price spike: actual mean 55.8 ct/kWh, max 99.4 (forecasts ~37.6); `matchedifs` 18.442, upstream 26.597; fresh fetch, all weather from the Open-Meteo API; first day with `matchedifs` and upstream (9c0c17c) shadows; hashes in `E/live/2026-12-03.md` |
| 2026-12-04 (Fri) | 18.916 | 3.757 | 4.415 | 4.407 | +0.658 | 12-03 09:26 | high, flat night (~28 ct/kWh across DE and neighbours); `matchedifs` 4.366, upstream 11.883; fresh fetch; hashes in `docs/live/2026-12-04.md` |
| 2026-12-05 (Sat) | 8.068 | 3.752 | 3.989 | 3.870 | +0.237 | 12-04 09:26 | actual mean 27.2 ct/kWh, down from 49.1 on 12-04; trees carried the high level (champion trees 8.567, mean 35.8; market 1.385, Timestral 2.409); `matchedifs` 3.879, upstream 23.505 (mean 50.8); weather from the Open-Meteo S3 bucket (API daily limit hit); hashes in `docs/live/2026-12-05.md` |
| 2026-12-06 (Sun) | 6.924 | 1.517 | 1.290 | 1.245 | −0.227 | 12-05 09:25 | trees again too high (champion trees 4.214, mean 30.1; Timestral 0.776, market 0.925); `matchedifs` 1.052, upstream 9.653 (mean 35.6); fresh fetch, all weather from the Open-Meteo API (matched grid from S3 after a 429); hashes in `docs/live/2026-12-06.md` |
| 2026-12-07 (Mon) | 10.033 | 4.645 | 4.689 | 4.344 | +0.044 | 12-06 09:25 | actual mean 35.3 ct/kWh, max 72.0; forecasts too low (champion mean 30.8; trees 2.622, Timestral 5.187, market 7.425); `matchedifs` 4.341, upstream 8.655; grid weather from the Open-Meteo API, zone stores from the S3 bucket; naive needed 11-30 prices, filled in the scoring store; hashes in `docs/live/2026-12-07.md` |
| **mean, 9 days** | 9.029 | 4.013 | 4.087 | 4.033 | +0.074 | | without 12-03: naive 6.829, app 2.222, champion 2.310, matched 2.222 |

**Midnight issue time from D = 2026-12-10** (owner decision of 2026-12-07; `docs/RUNBOOK.md`). Nothing was issued for
2026-12-08 and 2026-12-09, the change-over days. From D = 2026-12-10 the forecast is issued before D-1 00:00 Berlin, the
team forecast follows EPEX META's policy (so far equal to the champion), all weather comes from the S3 bucket, and the
champion's training weather is the S3-rebuilt history. The rows from then on are therefore not comparable with the rows
above (`docs/results/MIDNIGHT_GATE.md`: the earlier issue time alone cost the champion about +0.13 ct/kWh on 27
backtest days). The new rows start with 2026-12-10, scored on the evening of 2026-12-09.

| D | naive (D-7) | app | team (policy) | champion | `matched` | `matchedifs` | upstream | team − champion | issued UTC | notes |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-10 (Thu) | 37.693 | 3.091 | 3.034 | 3.034 | 2.558 | 2.635 | 3.905 | +0.000 | 12-08 21:52 | first midnight issue; calm day, actual mean 18.1 ct/kWh, all runs too high (champion +2.5); naive meaningless (D-7 = the 12-03 spike); policy 2026-12-07 = champion; residual load (scored 12-10 evening): champion trees 4.06 GW MAE, +2.72 GW too high, `matched` 2.54 GW, −0.08; `docs/live/eval_2026-12-10.md` |
| 2026-12-11 (Fri) | 31.433 | 1.373 | 1.312 | 1.312 | 1.393 | 1.393 | 1.830 | +0.000 | 12-09 22:36 | TSO wind/solar through D-2 23:45 only (late publication, last check 22:30 UTC); calm day, actual mean 17.7, champion +0.8 too high; shadows worse in 21-24; `docs/live/eval_2026-12-11.md` |
| 2026-12-12 (Sat) | 8.422 | 1.787 | 1.783 | 1.783 | 1.629 | 1.612 | 2.124 | +0.000 | 12-10 22:36 | TSO wind/solar through D-2 23:45 only (late publication; four fetches 21:39-22:30 UTC); calm, actual mean 18.8, champion +1.6 too high, mostly after 16:00; `docs/live/eval_2026-12-12.md` |
| 2026-12-13 (Sun) | 11.305 | 1.590 | 1.655 | 1.655 | failed | failed | 2.474 | +0.000 | 12-11 21:51 | full TSO inputs; `matched` and `matchedifs` FAILED (stored-only correction window on D-2 = 12-11 had no TSO rows: 12-11's onshore wind/solar were never published), not "all five ok" as first written; actual mean 14.6, champion +1.6 too high, mostly 06-10; RL of 12-12: champion trees +2.19 GW; `docs/live/eval_2026-12-13.md` |
| 2026-12-14 (Mon) | 15.226 | 2.879 | 2.807 | 2.807 | 2.639 | 2.551 | 2.254 | +0.000 | 12-12 21:55 | full TSO inputs, all five ok; actual mean 20.0, champion +2.8 too high, worst 16-21; upstream best of the day; RL of 12-13: champion trees +1.19 GW; `docs/live/eval_2026-12-14.md` |
| 2026-12-15 (Tue) | 9.884 | 1.591 | 1.680 | 1.680 | 1.690 | 1.713 | 2.604 | +0.000 | 12-13 21:55 | full TSO inputs, all five ok; first day under policy 2026-12-13 (= champion blend); calm, actual mean 16.4, champion +1.6 too high, mostly after 16:00; app best of the day; RL of 12-14: champion trees +0.24 GW; `docs/live/eval_2026-12-15.md` |
| 2026-12-16 (Wed) | 4.526 | 1.990 | 1.948 | 1.948 | 1.942 | 2.009 | 1.876 | +0.000 | 12-14 21:53 | full TSO inputs, all five ok; calm, actual mean 15.1, champion +1.9 too high, rising to +3.0 after 21:00; upstream best of the day; RL of 12-15: champion trees +2.30 GW; naive filled from the model store (scratch score copy lacked 12-09); `docs/live/eval_2026-12-16.md` |
| 2026-12-17 (Thu) | 2.558 | 1.896 | 2.087 | 2.087 | 2.325 | 2.310 | 1.745 | +0.000 | 12-15 21:54 | full TSO inputs, all five ok; actual mean 17.3, champion +2.0 too high, almost all of it an evening peak about 6 ct/kWh too high (16-21 MAE 5.2); upstream best of the day; RL of 12-16: champion trees +3.46 GW (load +2.0); `docs/live/eval_2026-12-17.md` |
| 2026-12-18 (Fri) | 2.271 | 0.945 | 0.947 | 0.947 | 0.846 | 0.890 | 0.662 | +0.000 | 12-16 21:54 | full TSO inputs, all five ok; quiet, actual mean 16.2, champion +0.9 too high (night, morning ramp, evening), exact 10-16; upstream best of the day; RL of 12-17: champion trees +3.24 GW, all of it load (+3.36); `docs/live/eval_2026-12-18.md` |
| 2026-12-19 (Sat) | 5.615 | 1.416 | 1.352 | 1.352 | 1.290 | 1.344 | 1.321 | +0.000 | 12-17 21:53 | full TSO inputs, all five ok; actual mean 13.2, champion bias −0.1 but too high before 10:00 and too low after; `matched` best of the day; RL of 12-18: champion trees +5.41 GW (wind −3.0, load +2.8); `docs/live/eval_2026-12-19.md` |
| 2026-12-20 (Sun) | 3.696 | 1.673 | 1.673 | failed | failed | failed | failed | | 12-18 21:53 | full TSO inputs; ONLY THE APP RAN: champion, `matched`, `matchedifs` and upstream failed the leak check (NL prices for 12-19 missing, energy-charts 404); team = app blend by policy fallback in every window; actual mean 18.2, app +1.0 too high, mostly 16-21; not issued, research only: champion would have scored 1.598 on full inputs and 1.590 with NL held; RL of 12-19: champion trees +0.77 GW; `docs/live/eval_2026-12-20.md` |
| 2026-12-21 (Mon) | 1.805 | 3.313 | 3.768 | 3.768 | 4.416 | 5.363 | 2.034 | +0.000 | 12-19 21:53 | full TSO inputs, all five ok, no zone held; Monday of Christmas week, actual mean 19.8, champion +3.8 too high, morning peak ~33 against 21.9 (06-10 MAE 8.0), trees +6.4; naive best of the day, upstream best run; load +3.8 GW in the morning against the TSO day-ahead figure (preliminary); RL of 12-20 not scorable (champion did not run); `docs/live/eval_2026-12-21.md` |
| 2026-12-22 (Tue) | 1.719 | 3.154 | 3.137 | 3.137 | 2.554 | 2.617 | 2.583 | +0.000 | 12-20 21:55 | full TSO inputs, all five ok, no zone held; Christmas week, actual mean 18.1, champion +3.1 too high, evening peak ~30 against ~21.5 (16-21 MAE 7.2), trees +5.0; naive best of the day, shadows best runs; RL of 12-21: champion trees +0.22 GW (load +2.6, wind +2.35); research split of 12-21: trees' morning +14.2 = load +4.5, wind/solar −0.9, mapping +10.6; `docs/live/eval_2026-12-22.md` |
| 2026-12-23 (Wed) | 2.848 | 1.139 | 1.144 | 1.144 | 1.080 | 1.105 | 2.592 | +0.000 | 12-21 21:54 | full TSO inputs, all five ok, no zone held; actual mean 14.7, no evening peak and a steep fall to 4-5 after 21:00; champion bias +0.1, weak only after 21:00 (MAE 3.4); `matched` best of the day; RL of 12-22: champion trees +3.22 GW (load +2.55); `docs/live/eval_2026-12-23.md` |
| 2026-12-24 (Thu) | 9.085 | 2.374 | 2.341 | 2.341 | 2.458 | 2.438 | 4.922 | +0.000 | 12-22 21:54 | full TSO inputs, all five ok, no zone held; Christmas Eve, actual mean 8.2, near zero 02-07, late morning rise; champion +2.3 too high, morning rise expected ~2 h early (06-10 MAE 4.7); champion best of the day; RL of 12-23: champion trees +2.56 GW (load +4.1); weather on D=12-25 ifs025 only; `docs/live/eval_2026-12-24.md` |
| 2026-12-25 (Fri) | 2.661 | 1.878 | 1.940 | 1.940 | 1.961 | 1.940 | 5.648 | +0.000 | 12-23 22:30 | full TSO inputs after two refetches; AT prices held; all five ok; data push first rejected (research commits on data main), rebased and pushed by hand at 22:30:40; scored late on 12-27 (energy-charts outage); Christmas Day, actual mean 13.5, champion +1.9 too high, mostly night and morning; app best of the day; RL of 12-24 +4.61 GW (load +4.3), of 12-25 +2.17 GW; `docs/live/eval_2026-12-25.md` |
| 2026-12-26 (Sat) | | | | | | | | | NOT ISSUED | energy-charts 503 for DE prices and TSO of 12-25 from 21:39 to 22:41 UTC; SMARD DE passed the equality check, SMARD AT failed it (max 19.04), AT lacked two days, no two-day hold rule; coordinator: miss the day; `docs/live/missed_2026-12-26.md` |
| 2026-12-27 (Sun) | | | | | | | | | NOT ISSUED | energy-charts down (503); price fill validated, TSO repeat rejected by CF-PANEL's backtest, NO-GO; the 12-25 nightly firing reached this session a day late, no cycle ran; `docs/live/missed_2026-12-27.md` |
| 2026-12-28 (Mon) | | | | | | | | | NOT ISSUED | energy-charts unreachable (connection reset, ws_closed_mid_exchange) 21:38 to 22:41 UTC; DE prices and TSO end 12-24; no fallback in force; `docs/live/missed_2026-12-28.md` |
| 2026-12-29 (Tue) | 13.503 | 1.148 | 1.149 | 1.149 | 1.494 | 1.490 | 1.010 | +0.000 | 12-27 22:01 | full TSO inputs after the outage (backfilled 12-24..12-28), no zone held, all five ok; pushed and verified on origin/main 22:01:39; weather ifs_fallback; very cheap, actual mean 4.6; champion +1.1 too high, morning rise expected too early (06-10 MAE 2.4); upstream best of the day; no RL score (12-28 not issued); `docs/live/eval_2026-12-29.md` |
| 2026-12-30 (Wed) | | | | | | | | | 12-28 22:36 | TSO through D-2 only (12-29 not served after four fetches; --tso-through-d2, labelled); no zone held; all five ok; pushed and verified 22:36:46 |
| 2026-12-31 (Thu) | | | | | | | | | NOT ISSUED | energy-charts unreachable (connection reset) 21:40 to 22:42 UTC; DE prices end 12-29, TSO 12-28 (D-3); no fallback in force; `docs/live/missed_2026-12-31.md` |
| 2027-01-01 (Fri) | | | | | | | | | NOT ISSUED | energy-charts 504 on TSO and neighbour prices 21:42 to 22:34 UTC (DE prices served); TSO ends 12-28 (D-4), neighbours 12-29 (two days short); no fallback applies; `docs/live/missed_2027-01-01.md` |
| 2027-01-02 (Sat) | | | | | | | | | NOT ISSUED | energy-charts 504 and resets with brief 200s; three runs (21:37, 22:06, 22:25 UTC) all stopped at the input check; DE prices end 12-31, TSO 12-28, neighbours 12-29; `docs/live/missed_2027-01-02.md` |
| 2027-01-03 (Sun) | | | | | | | | | NOT ISSUED | energy-charts 504/502 and no responses; two runs (21:37, 22:01 UTC) stopped at the input check; DE prices end 12-31, TSO 12-28, neighbours 12-29; `docs/live/missed_2027-01-03.md` |

Members on 2026-11-29: app 1.013 / 1.000 / 1.027; champion 0.992 / 0.977 / 1.009; `matched` 0.966 / 0.914 / 0.966.
Residual load 2026-11-28 (GW MAE): champion trees 2.05, mixed 1.35; `matched` trees 1.62, mixed 1.59.
Residual load 2026-11-29 (GW MAE): champion trees 1.86, mixed 1.29; `matched` trees 2.13, mixed 1.23 (wind under-forecast ~2.5 GW, stale weather).
Members on 2026-12-02: app 1.955 / 1.421 / 1.554; champion 1.590 / 1.464 / 1.518; `matched` 1.090 / 1.387 / 1.459.
Residual load 2026-12-01 (GW MAE): champion trees 0.93, mixed 1.01; `matched` trees 1.00, mixed 1.06.
Residual load 2026-12-02 (GW MAE): champion trees 1.49, mixed 1.50; `matched` trees 3.15, mixed 2.13 (`matched` d2 wind boosters under-forecast wind by 3.05 GW; its price blend was still the best of the three that day).
Residual load 2026-12-03 (GW MAE against the TSO day-ahead forecasts): champion trees 1.22, mixed 1.14; `matched` trees 1.38, mixed 1.17; `matchedifs` trees 1.24, mixed 1.10 (all under-forecast by about 1 GW, mostly load: TSO load 1.5 GW above the base input).
Residual load 2026-12-04 (GW MAE against the TSO day-ahead forecasts): champion trees 1.51, mixed 0.73; `matched` trees 0.85, mixed 0.63; `matchedifs` trees 0.98, mixed 0.65 (champion trees under-forecast by 1.2 GW).
Residual load 2026-12-05: champion trees 1.35, mixed 1.23; `matched` trees 1.72, mixed 1.35; `matchedifs` trees 1.72, mixed 1.23 (all under-forecast, by 0.9–1.7 GW; load inputs 1.3–1.6 GW below the TSO forecast).
Residual load 2026-12-06: champion trees 1.10, mixed 0.64; `matched` trees 1.18, mixed 0.74; `matchedifs` trees 1.88, mixed 0.86 (all under-forecast, by 0.6–1.9 GW).

Members on 2026-11-28 (trees / Timestral / market route): app 0.803 / 1.032 / 0.833; champion 0.950 / 1.070 / 0.841;
`matched` 0.931 / 1.127 / 0.866. Residual-load scores follow on 11-29.
