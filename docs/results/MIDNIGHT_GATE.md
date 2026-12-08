# The cost of the midnight issue time (backtest, 2026-12-08)

The owner moved the lab's issue time from D-1 12:00 Berlin (the auction gate) to D-1 00:00 Berlin on 2026-12-07. This
note gives the expected MAE cost of that move, measured by running the frozen champion (37978d1, rl base) and the two
shadows at both gates on the same stored days and the same inputs. It also records the bit-identity check of the old
code path and how the inputs were rebuilt.

## Inputs

The fork's scratch (the app's stores, the weather archives, the stored backtest npz) was lost with the old session. For
this note everything was rebuilt on 2026-12-08:

- prices, TSO figures and gas from energy-charts and THE (`lab/live/bootstrap_stores.py`; scratch only);
- the app's zone and grid weather stores from Open-Meteo's S3 bucket (`--parts weather-s3`), because the free
  historical-forecast API could not deliver 21 months of nine stores in a night (about 300 s for three days of one
  zone);
- previous-runs vintages d1..d3 from the previous-runs API (`lab/inputs/fetch_vintages.py`): zones 2026-09-01 to
  11-30, the DE grid 2025-10-01 to 2026-12-06 (also the d2 history of the matched boosters);
- the IFS archive from the data repository (`inputs/ifs/`).

These are not the inputs of the fork's stored backtest (API weather archive, vintages fetched in November), so absolute
MAEs differ from the recorded ones. Both gates read exactly the same inputs; only the information set differs.

## Bit-identity of the old code path

On 2026-10-14 the working-tree harness with `--gate noon` (run twice) and the pinned `lab/upstream/faithful_bt_37978d1.py`
(once) produced identical npz files: all 33 arrays and the meta (timings excluded). The original reference file
(`faithful/out_strict`) was lost with the old scratch, so the pinned harness on the rebuilt inputs is the reference
(coordinator decision, 2026-12-07). On the rebuilt inputs the champion's MAE that day is trees 3.402, Timestral 2.888,
market 2.244, issued 2.760 ct/kWh; the recorded figures (`docs/results/faithful/README.md`) are 3.410, 2.669, 2.196 and
2.614. The difference comes from the rebuilt weather inputs.

## Sample and method

The champion ran on 27 stored days (2026-09-08 to 11-25, every third day), the shadows `matched` and `matchedifs` on 14
of them (every second of those). One process per day and gate, `faithful_bt.py --gate noon|midnight`. The table is
`lab/harness/gate_cost.py`: mean daily MAE in ct/kWh, the paired difference midnight minus noon, with a 90 % circular
block bootstrap (7-day blocks of sample days, so the blocks span about three weeks of calendar time). At the noon gate a
quarter of D's quarter hours used 1-day-old grid weather and the rest 2-day-old; at the midnight gate none used 1-day-old
weather, three quarters used 2-day-old and the evening (after 17:00 UTC) 3-day-old weather.

## Results

| run | days | member | noon | midnight | midnight − noon [90 %] |
|---|---|---|---|---|---|
| champion | 27 | issued | 1.904 | 2.035 | +0.131 [+0.045, +0.236] |
| champion | 27 | trees | 2.078 | 2.288 | +0.210 [+0.096, +0.326] |
| champion | 27 | Timestral | 2.096 | 2.211 | +0.115 [−0.006, +0.260] |
| champion | 27 | market | 2.063 | 2.082 | +0.020 [−0.081, +0.123] |
| matched | 14 | issued | 1.708 | 1.770 | +0.062 [+0.010, +0.115] |
| matchedifs | 14 | issued | 1.693 | 1.751 | +0.057 [+0.003, +0.114] |

On the 14 shadow days the champion's cost was +0.062 [−0.045, +0.170] (1.784 → 1.846), the same size as the shadows'.

By local window, midnight minus noon (issued blend, ct/kWh):

| run | 00-06 | 06-10 | 10-16 | 16-21 | 21-24 |
|---|---|---|---|---|---|
| champion (27) | +0.091 | −0.018 | −0.060 | +0.385 | +0.368 |
| matched (14) | −0.125 | +0.020 | −0.011 | +0.233 | +0.356 |
| matchedifs (14) | −0.105 | +0.018 | −0.009 | +0.212 | +0.310 |

Residual-load MAE of the trees (GW, against the TSO figures) rose from 2.61 to 2.91 for the champion, from 2.24 to 2.59
for `matched` and from 2.10 to 2.45 for `matchedifs`.

The shadows against the champion at the same gate, on the 14 days: at noon `matched` −0.076 [−0.135, −0.018] and
`matchedifs` −0.091 [−0.177, −0.005]; at midnight `matched` −0.076 [−0.138, −0.013] and `matchedifs` −0.095
[−0.182, −0.009].

## Reading

The earlier issue time costs the champion about 0.13 ct/kWh of daily MAE on this sample, roughly 7 % of its noon MAE,
with a wide interval. Almost all of it sits in the evening windows 16-21 and 21-24, which are the quarter hours whose
weather moves from a 2-day-old to a 3-day-old forecast, and it shows up in the tree member and the residual load (about
0.3 GW worse) rather than in the market route, which does not read the weather. The shadows lose about half as much, and
their advantage over the champion is the same at both gates. The sample is 27 (and 14) days from September to November,
so these are rough sizes; the forward record at the new gate will refine them. The cost of the switch from API to S3
weather itself (coordinator item, 2026-12-07) is not measured here: the S3 vintages need the bucket's per-run files, which
are slow to read, and that comparison follows separately.
