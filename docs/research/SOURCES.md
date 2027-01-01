# Second source for energy-charts inputs (research, CF-PANEL)

Status on 2027-01-01 22:30 UTC. This is a doc only: nothing in `lab/live`, `lab/policy` or `nightly.sh` changes. No price values are shown here. The comparisons ran in scratch (`/tmp/lab_sp/cf_panel/sources/`).

## Question and what it decides

energy-charts failed on 7 of the 9 issue evenings up to 01-01. The question is whether a keyless source, on a host the environment already allows, can supply the following exactly:

- the TSO day-ahead series (`generation_v1_DE_LU`: tso_wind, tso_solar, tso_load);
- the seven neighbour day-ahead prices (`prices_v3_<zone>`).

If one can, the live fetch can fall back to it without changing model inputs. Failure would be a source that matches only approximately, because the models were trained on energy-charts values.

## Result: SMARD is the same data, published on business days only

| store series | SMARD chart_data (filter / region, `index_quarterhour`) | conversion |
|---|---|---|
| tso_wind | 123 (forecast wind onshore) + 3791 (forecast wind offshore), region `DE` | MWh per QH × 4 / 1000 → GW |
| tso_solar | 125 (forecast PV), region `DE` | same |
| tso_load | 411 (forecast consumption, total), region `DE` | same |
| prices AT, BE, FR, NL, SE_4, DK_1, DK_2 | 4170, 4996, 254, 256, 258, 252, 253, region `DE-LU` | EUR/MWh ÷ 10 → ct/kWh |
| prices DE_LU (already in `load_panel.py`) | 4169, region `DE-LU` | same |

### Equality against the stored energy-charts history

The window is 2026-10-19..2026-12-24 UTC: 67 days and 6,432 QH. It includes the 100-QH DST day 10-25, aligned in UTC with no local-time conversion.

- **TSO:**
  - all three series have max |diff| 0.0001 GW, which is the rounding step;
  - MAE ≤ 0.00004 GW and bias ≈ 0;
  - no store QH is missing at SMARD.
- **TSO, wrong region:** region `DE-LU` is not equal, because it includes Luxembourg. Bias is +0.63 GW for load, +0.07 for wind and +0.02 for PV. The fallback must use `DE`.
- **Prices:**
  - AT, BE, FR, SE_4, DK_1 and DK_2 are equal, with max |diff| < 3e-6 ct/kWh (a float artefact);
  - NL is equal except local day 2026-12-19. There the store holds one constant value for all 96 QH, while SMARD has an ordinary shaped day. The store value looks like a fill, so this is a defect in the store, not in SMARD.
- **The earlier AT failure (max 19 ct/kWh):**
  - it came from comparing SMARD's hourly product (`index_hour`) with the QH store;
  - hourly forward-filled to QH gives max |diff| 12–23 ct/kWh for every zone, with bias ≈ 0;
  - the quarter-hour product is exact.

**Live-time check (DAILY, 2027-01-01):**

- DAILY compared the D-1 rows as read live in 18 evening snapshots (12-10..12-30) against the current stores. TSO wind, solar and load and all prices have max |diff| 0, with 0% of rows changed.
- The only exception is AT on D = 12-25, which was our own neighbour hold, not a revision.
- So energy-charts does not revise these series after the fetch, and equality with the final store implies equality with what the live run reads.

**Flat (back-filled) days in the stores:**

- DAILY's flat-day scan of the current stores found three whole back-filled days: NL 2026-11-21, FR 2026-11-21 and NL 2026-12-19.
- In the store copy I compared (bootstrapped 2026-12-23), NL 12-19 is flat and differs from SMARD, as above.
- In that same copy, NL and FR on 11-21 are *not* flat: 95 and 93 distinct values, and they equal SMARD exactly.
- Resolved (DAILY, 2027-01-01): the live stores have held flat NL and FR for local 11-21 since their first bootstrap, around 12-07/08. The back-fill has the same signature as NL 12-19: the first QH of the next day is repeated.
- My fresh fetch on 12-23 got the real 11-21, because energy-charts serves it now. The live store refetches only missing ranges, so it kept the fill.
- So two stores with independent histories differ, and a fresh bootstrap is not reproducible against the live store. Any replay or research store built by a fresh fetch can differ from what the live models trained on, on these days at least.
- NL 12-19 was still flat in energy-charts' answer on 12-23. Whether energy-charts has since repaired it is unknown while its API is down.
- In every case, SMARD has an ordinary day and can replace the fill.

### Completeness on the outage days

All ten series are complete, 96/96 QH, on every local day from 12-24 to 12-31. Load and all prices are also complete on 01-01. So past outage days can be backfilled exactly from SMARD.

### Publication time relative to the 21:30 UTC fetch

The live fetch on the evening of D-2 needs every series through the end of D-1 (the cutoff).

What the `Last-Modified` headers on SMARD's current weekly files show:

| series | last write | data through (local day) |
|---|---|---|
| wind, PV | Wed 12-30 17:06 UTC | 12-31 |
| load | Thu 12-31 09:01 UTC | 01-01 |
| prices | Thu 12-31 12:25–12:32 UTC | 01-01 |

- Nothing was written on 01-01.
- So at the 01-01 fetch, for D = 01-03, SMARD lacked:
  - 01-02 prices;
  - 01-01 and 01-02 wind and PV;
  - 01-02 load.
- On the one ordinary weekday observed (12-30), the D+1 TSO figures were there by about 17:06 UTC, inside the window. On 12-31, prices were there by about 12:30 UTC.
- Whether SMARD writes on Saturdays and Sundays is being checked at about 21:05 UTC on 01-02, 01-03 and 01-04 with `timing.sh` (scratch).

The weekday claim rests on one observation, because `Last-Modified` shows only the latest write of each weekly file.

## Other sources (not probed, each a new host)

- **Prices:** the ENTSO-E Transparency platform (needs a key, which is ruled out here), the EPEX site and Nord Pool (terms of use and scraping).
- **TSO wind/PV:**
  - netztransparenz.de (free but registered OAuth client credentials, so it needs the owner to register; never via chat);
  - the four TSO sites: 50hertz.com, amprion.net, tennet.eu, transnetbw.de. Four parsers would be needed, and the sum would still need checking against the store.
- **TSO load:** the day-ahead total-load forecast has no TSO-site equivalent outside ENTSO-E.
- **energy-charts' own citation:** energy-charts' API was unreachable, so I could not read its source notes.

I recommend no new host until the weekend timing is known.

## Proposed minimal fallback (design only)

1. **Source order per series:**
   - energy-charts;
   - then SMARD, with the filters and regions above, quarter-hour product only;
   - then the existing live handling: the neighbour hold for prices, and the input-check stop for TSO.
   - Never a TSO hold. HOLD_12-27 arm B showed that repeating TSO days collapses the RL wind forecast through the `ts` feature.
2. **Equality gate:**
   - Each evening on which both sources answer, compare the last 14 complete local days of every series in scratch.
   - Accept SMARD as the fallback for a series only if max |diff| ≤ 0.001 GW (TSO) or ≤ 1e-4 ct/kWh (prices) on every QH. Exception: days already flagged as store defects, such as NL 12-19.
   - Log the statistics (max, MAE, bias, n) to the input log; these are aggregates, never values.
   - If the gate has not passed within the last 7 evenings, treat SMARD as unvalidated and do not use it.
3. **Completeness rule:**
   - Use SMARD for a series only if it has all 96 (92/100 on DST days) QH for every day the gap needs through D-1.
   - Otherwise fall through to the next step. Never mix partial days from two sources.
4. **Labels:**
   - Record in `input_log`, per series: `source: energy-charts | smard | held`, with the SMARD filter id and file `Last-Modified`.
   - Set `inputs_fallback: {series: "smard"}` beside the existing `inputs_held`, so scoring can separate these days.
   - Forecasts keep the LIVE label: an exact-equality fallback changes no input.
5. **Repairing flat days**, two options:
   - (a) Overwrite NL 11-21, FR 11-21 and NL 12-19 from SMARD under the equality gate.
   - (b) A fresh bootstrap of the affected stores from energy-charts. This would repair 11-21, which energy-charts now serves correctly. It repairs 12-19 only if energy-charts has since fixed it.
   - Either option changes training data under the deployed champion, so it goes through DAILY's store path and is logged.
6. **Backfill:** after an outage, rewrite the missing store days from SMARD under the same gate. The strict-panel loader (`lab/research/cf/panel/load_panel.py`) already does this for DE_LU.

## What this does and does not buy

- **Weekday evenings:** a weekday energy-charts failure would not lose the issue, if the weekday publication pattern holds.
- **Holiday, and possibly weekend, evenings:** SMARD has not published by the fetch, so this fallback does not prevent those losses. Of the 7 lost issues, several fell on 12-24..01-01, which is mostly holidays.
- **Still open:**
  - the weekend timing;
  - how many of the 7 lost evenings SMARD would have covered. That needs the SMARD write times for those evenings, which its headers no longer show.
