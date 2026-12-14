# The positive price bias of the first midnight days (diagnosis, 2026-12-13/14)

On every one of the first five midnight-issued days, 2026-12-10 to 12-14, the champion forecast too high: +2.52, +0.83,
+1.63, +1.59 and +2.76 ct/kWh, on calm days with mean prices of 15 to 20 ct/kWh. The coordinator asked whether this is an
input problem, since it coincides with the switch to S3 weather and the S3-rebuilt training history. Nothing live was
changed for this note.

## 1. Which input carries the residual-load error

The champion's base boosters against the TSO day-ahead figures, which are the boosters' training target (GW, mean over
the day; 12-11 cannot be scored because its onshore wind and solar were never published):

| day | TSO wind (GW) | load | wind | solar | residual load (trees) |
|---|---|---|---|---|---|
| 12-10 | 34.1 | −0.30 | −3.42 | +0.41 | +2.72 |
| 12-12 | 21.4 | −0.32 | −2.55 | +0.03 | +2.19 |
| 12-13 | 31.0 | −1.37 | −2.50 | −0.07 | +1.19 |
| 12-14 | 17.6 | +1.84 | +1.47 | +0.14 | +0.24 |

On the three windy days the underestimated wind carries all of the residual-load error, and the price errors have the
same sign. On 12-14 the residual load was nearly right and the price was still 2.8 too high, so that day's error is in
the price models, not the inputs. Against the realised figures (energy-charts public_power) the TSO's own day-ahead wind
was too low as well, by −3.6, −2.6 and −0.1 GW on 12-10, 12-12 and 12-13, mostly onshore, and the champion's wind was
−7.1, −5.1 and −2.7 GW below the realised wind.

## 2. Is the S3 weather lower than the API's?

No. For the same vintage and valid hours (12-01 to 12-06; the nightly S3 grid previous-runs files against the
previous-runs API vintages fetched on 12-08), S3 wind at 120 m is slightly higher than the API's, by +0.2 to +0.9 km/h
(2–7 %) for d1, d2 and d3; temperature agrees; shortwave radiation is higher by +5 to +9 W/m² (about 25 %). The S3 wind
the champion received on the issue nights agrees with the later short-lead S3 values for the same hours (−1.4, +1.1,
−0.4, +0.1 and 0.0 km/h for 12-10 to 12-14). A direct comparison of the live days with API forecasts could not be made:
the free API was rate-limited in the evening and reset connections just after its 00:00 UTC reset.

## 3. Skew backtest: S3 against API weather in the forecast window

The champion at the midnight gate on three stored days, once with API grid vintages and once with S3 grid vintages
(s3_weather.py vintage, the bucket's per-run files), everything else equal (zones on API vintages, S3 training history):

| day | MAE API → S3 | price bias API → S3 | wind error (GW) API → S3 |
|---|---|---|---|
| 11-10 | 4.117 → 4.167 | −3.63 → −3.53 | −0.29 → −0.53 |
| 11-13 | 1.643 → 1.550 | +0.44 → +0.13 | +0.14 → +0.20 |
| 11-16 | 3.022 → 3.270 | −2.99 → −3.26 | −1.12 → −0.64 |

The S3 grid changes the MAE by about +0.07 on average and does not push the price bias up. Three days are few; the S3
per-run reads are slow (about 14 minutes for nine days of the grid), so a wider sample, and the zone stores, can be added
over the coming days. In the full Sep–Nov backtest at the midnight gate (27 days, S3 training history, API vintages) the
champion's wind error was +0.54 GW, its residual load −1.41 GW and its price bias −0.73 on average. The daily wind
errors ranged from −5.3 to +6.0 GW, and on the windiest days (TSO wind above 30 GW) they averaged about −1.2 GW.

## 4. The noon record on API weather

On the calm days of the old 09:10 record (11-28, 11-29, 12-01, 12-02; mean prices 19 to 24 ct/kWh, API weather, the
fork's API history) the champion's price bias was +0.38, −0.16, −0.66 and −0.96, and its wind error +1.0, −2.5, 0.0 and
−0.8 GW. There is no consistent sign there.

## 5. Weather or mapping? The wind booster on short-lead weather

To separate the weather→wind-power mapping from the forecast weather, the champion was rerun on each windy day's issue
snapshot with D's grid weather (D-1 21:00 to D 03:00 UTC, 31 hours) replaced by the short-lead S3 values that later
nightly fetches stored for the same hours. These are the nearest to realised weather that we hold; realised hub-height
wind itself is not available to the lab. Everything else stayed as issued. Unmodified, the same rerun reproduces the
issued forecast (blend mean 20.63 against 20.6 issued on 12-10).

| day | TSO DA wind | realised wind | booster on issued forecast | booster on short-lead weather | remaining vs TSO DA |
|---|---|---|---|---|---|
| 12-10 | 34.1 | 37.7 | 30.7 (−3.42) | 34.1 | +0.05 |
| 12-12 | 21.4 | 24.0 | 18.9 (−2.55) | 20.8 | −0.61 |
| 12-13 | 31.0 | 31.1 | 28.5 (−2.50) | 28.0 | −3.03 |

GW, daily means. On 12-10 and 12-12 most or all of the deficit came from the forecast weather, although the mean grid
wind changed by only +1.1 and +0.6 km/h. The booster is sensitive to where the wind sits on the grid, not only to its
mean. On 12-13 the deficit stays with good weather, so on that day the mapping itself underestimates by about 3 GW. With
three days the evidence does not single out the S3-rebuilt training history: the mapping was right on one windy day
(12-10, TSO wind 34 GW) and short on another (12-13, 31 GW). A test of the training history would retrain the boosters on
an API history for the same period (the slow historical-forecast API) and compare on these days. Against the realised
wind every variant stays about 3–3.6 GW low, because the TSO's own day-ahead forecast, which the boosters learn, was low
on 12-10 and 12-12.

## 6. S3 against API training history for the wind booster (2026-12-14)

Does the S3-rebuilt training history make the wind mapping weaker? Over 90 days, 2026-09-09 to 12-07, the grid weather
was fetched once from the free historical-forecast API (three 30-day requests just after the 00:00 UTC reset, 26–84 s
each), the host the fork's stores were built from. Two DE wind boosters were trained the app's way
(`generation_features`, the same LightGBM parameters and rounds, TSO day-ahead wind as target) on that same window: one on
the S3 store history and one on the API history. Each predicted the three windy days. Script:
`lab/harness/wind_booster_history_test.py`. A 90-day booster is not the champion's 540-day one, so the comparison between
the two is what matters, not the levels.

The two histories have the same mean hub-height wind over the window (S3 21.66 km/h, API 21.52, +0.14). Wind error
against TSO day-ahead wind, GW:

| day | S3-trained, issued S3 forecast | API-trained, issued S3 forecast | S3-trained, short-lead | API-trained, short-lead |
|---|---|---|---|---|
| 12-10 | −3.56 | −3.94 | −1.35 | −1.93 |
| 12-12 | −1.67 | −1.57 | +0.20 | +0.85 |
| 12-13 | −2.37 | −2.99 | −2.70 | −3.28 |

The API-trained booster is no better; on most cells it is slightly worse. The S3-rebuilt training history is therefore
not the cause of the windy-day deficit. What remains is the forecast weather at the midnight lead (section 5: the deficit
shrinks with short-lead weather on two of three days) and, on some days such as 12-13, the mapping at high wind
regardless of the history it was trained on.

## 7. Pricing: members, windows, the price-side inputs and a noon rerun (2026-12-14)

**Bias of the champion by member and local window** (forecast minus price, ct/kWh, the six midnight days 12-10 to 12-15):

| day | trees | Timestral | market | blend | 00-06 | 06-10 | 10-16 | 16-21 | 21-24 |
|---|---|---|---|---|---|---|---|---|---|
| 12-10 | +1.91 | +3.05 | +2.59 | +2.52 | −0.78 | +2.81 | +4.84 | +4.16 | +1.33 |
| 12-11 | +0.06 | +0.91 | +1.52 | +0.83 | +1.78 | +1.28 | +1.41 | +0.11 | −1.65 |
| 12-12 | +1.32 | +3.12 | +0.45 | +1.63 | +0.52 | +0.70 | +1.61 | +2.97 | +2.92 |
| 12-13 | +1.67 | +1.51 | +1.58 | +1.59 | +2.13 | +3.13 | +1.33 | +0.74 | +0.37 |
| 12-14 | +3.01 | +3.05 | +2.21 | +2.76 | +0.61 | +2.43 | +3.62 | +5.12 | +1.83 |
| 12-15 | +1.87 | +1.00 | +1.83 | +1.57 | +0.29 | +0.92 | +1.27 | +3.52 | +2.33 |
| mean | +1.64 | +2.11 | +1.70 | +1.82 | +0.76 | +1.88 | +2.35 | +2.77 | +1.19 |

All three members are too high by similar amounts, so the bias is not a member's own fault; it points at an input or a
level that all three share. It is largest in the afternoon and early evening (10-21).

**Price-side inputs, midnight against noon for the same D.** The champion cuts prices, gas and TSO figures at D-1 23:45
local at both gates, so the last known prices (all of D-1), the gas day used (D-1, the newest the cut keeps) and the end
of Timestral's price context (D-1 23:45) are the same at both gates. The only gate difference on the price side is
that at midnight gas day D-1 has not started yet, so its value can still move before it settles. In the issued midnight
snapshots that value was above its final value on every day that can be checked: by +0.14, +0.34, +0.14, +0.25 and +0.61
EUR/MWh for 12-10 and 12-12 to 12-15 (no snapshot of 12-11 is kept). A noon run would probably read a value closer to
the final one, but this was not measured. Gas itself fell over the period, from 88.0 EUR/MWh (gas day 12-03) to 73.3
(12-15). Each run prices D with gas day D-1 as it stood at issue, which was 0.5 to 3.5 EUR/MWh above gas day D's final
value. That pushes every member somewhat upward at either gate (very roughly 0.1–0.5 ct/kWh in gas-marginal hours, a
rough estimate, not a model run), which is well below the bias.

**Noon rerun of two live days on the same inputs.** For D = 12-14 and 12-15 the issued midnight snapshot was copied, and
every weather store's rows from D-2 12:00 UTC onward were replaced by the newest S3 runs published by D-1 10:00 UTC. That
is the noon gate minus an hour, what a noon run would have read (S3 `latest` mode;
`lab/harness/noon_equivalent_snapshot.py`). Prices, gas and TSO figures were left as issued, since both gates cut them
at D-1 23:45; the gas value of D-1 is therefore the midnight one in both runs, so the rerun does not test the small gas
difference between the gates. The champion then ran at `--gate noon`.

| day | member | midnight (issued) MAE / bias | noon-equivalent MAE / bias |
|---|---|---|---|
| 12-14 | blend | 2.807 / +2.76 | 3.611 / +3.57 |
| 12-14 | trees · Timestral · market bias | +3.01 · +3.05 · +2.21 | +3.93 · +3.68 · +3.09 |
| 12-15 | blend | 1.680 / +1.57 | 1.497 / +1.37 |
| 12-15 | trees · Timestral · market bias | +1.87 · +1.00 · +1.83 | +1.82 · +0.71 · +1.57 |

With fresher weather the champion was just as biased on these two days: worse on 12-14, slightly better on 12-15. In the
16-24 windows the noon-equivalent bias was +5.11 against +3.89 on 12-14, and +2.42 against +3.08 on 12-15. The positive
bias of these days is therefore not a product of the midnight issue time. Caveat: the noon-equivalent weather is S3, and
the training history is the S3 rebuild in both runs, so this compares the gates, not the weather sources.

## Reading

S3 forecast weather that is lower than the API's is ruled out as the cause: S3 wind is, if anything, slightly higher, and
swapping it into the backtest does not raise the price bias. The bias of the first midnight days has two parts. On windy
days the boosters underestimate wind by 2.5–3.4 GW, which the backtest also shows at high wind, though more weakly
(−1.2 GW). On a day with correct inputs (12-14) the price models are still too high. Five days do not separate a
seasonal effect (December, high wind), the longer lead of the midnight gate (the backtest found the evening windows
costliest) and noise; the 7-day block view of the forward record will. Section 5 adds that on two of the three windy days the forecast weather, not the mapping, carried the wind deficit. On
the third the mapping did. Section 6 rules out the S3-rebuilt training history: a booster trained on the API history of
the same 90 days does no better. What could still be checked is the zone weather in the skew backtest. Section 7 adds that all three price members share the bias and that a noon run on the same inputs
would have been as biased, so the issue time is not the cause on these days. The open causes are the price models' level
in a period of falling gas and calm prices, and the windy-day wind shortfall; neither is clearly an input fault.
