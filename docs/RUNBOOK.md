# Runbook: nightly operation of the lab (midnight cycle)

Current commands. `docs/LIVE.md` is the record of how the live forecast came about; where it differs, this file wins.
Times are UTC unless marked Berlin.

**Issue time (owner decision, 2026-12-07).** The forecast for delivery day D is issued at **D-1 00:00 Europe/Berlin**
(23:00 UTC on D-2 in winter, 22:00 UTC in summer), a 24-48 h horizon. No input published after that moment may be used,
and the forecast must be pushed before it. Until 2026-12-07 the gate was D-1 12:00 Berlin with a 09:10 UTC run (last
issued day 2026-12-07); that path is still in the code as `--gate noon` for replays and the bit-identity check.

Everything runs in Claude cloud sessions: a scheduled task fires into the EPEX DAILY session at about **22:37 Berlin on
D-2** (an earlier start leaves room for one rerun after a container restart; the information cut-off is still the
00:00 Berlin gate), and the session checks out and pulls the lab's `main`, then runs `lab/live/nightly.sh`. A second
firing at **23:30 Berlin** is a watchdog: if `forecasts/<D>/` is not on the data repository's `main` by then, the cycle
is rerun at once. `nightly.sh` is idempotent for that case: one run at a time (`$LAB_SP/nightly.lock`), an issued day is
not forecast again, a forecast issued in scratch is exported as it is, issued files are never overwritten, a scored day
is not scored again, and a late push is written into the note. Nothing runs on a local machine and no systemd timer is
in use (`install/` is kept for a self-hosted setup, but its 09:10 timers are obsolete).

## What a fresh container needs, and where it comes from

| what | source | cold cost (measured 2026-12-07) |
|---|---|---|
| `tsvenv`, `omvenv`, `venv` | `lab/setup_env.sh` from `lab/env/*.lock.txt` | 63 s with an empty uv cache |
| Timestral weights | `lab/setup_env.sh --weights` (sets `HF_HUB_DISABLE_XET=1`: the egress proxy refuses the xet host) | 19 s |
| upstream 9c0c17c | `lab/upstream/fetch_upstream.sh` | seconds |
| prices (8 zones), TSO wind/solar/load, THE gas, from 2025-03 | `lab/live/bootstrap_stores.py` (the app's store classes; energy-charts' 31 s spacing) | 717 s cold; 2 s warm (warm stores are left to the live fetch) |
| the app's weather stores (8 zones, DE grid) and the grid d2 histories | the data repository, `inputs/weather/` (`lab/live/weather_archive.py restore`); without it, an S3 rebuild (`bootstrap_stores.py --parts weather-s3`) | 9 s restore; ~25 min S3 rebuild |
| the IFS archive and the MOSMIX station map | the data repository, `inputs/ifs/`, `inputs/mosmix/points.json` (same command) | seconds |
| `scores.csv` | the data repository, `scores/scores.csv` (seeded once into scratch) | — |

**No prices are persisted anywhere.** The price history is refetched into scratch on every cold start and lives only
there. **Live weather: S3, every night, for every member (owner's decision of 2026-12-07).** The free Open-Meteo HTTP
API's daily quota (10,000 units, reset 00:00 UTC) is shared on the cloud egress IP and is spent by the evening (seen at
16:42 UTC on 2026-12-07), and the owner decided against a paid key. So that the source does not flip between API and S3
depending on who spent the quota, `live_fetch.py` reads the weather from Open-Meteo's S3 open-data bucket every night
(default `--weather-source s3`, logged as `weather source flag` in the input log and as `s3` per store); the grid
previous-runs file for the matched shadows comes from S3 as well and is added to the d2 history with an `s3` label
(`dense/grid_prev_hist.sources.json`). The 540-day weather history cannot be refetched at night: that is why it is kept
in the data repository.

**Where the stored weather history came from (2026-12-08).** The old scratch was lost, and the planned rebuild from the
free API after the 00:00 UTC reset was not possible: the historical-forecast host needed about 300 s for three days of
one zone and reset connections, so 540 days of nine stores could not be fetched in a night. The history was rebuilt
from the S3 bucket instead (`bootstrap_stores.py --parts weather-s3`: the `data/` series the API itself reads, one
process per store-month, 21 months x 9 stores in 22 minutes) and exported to `inputs/weather/` (30 MB). This matches
the standing live source (S3). It is not the API archive the fork's stores held, so the champion's training weather
changed with it; the gate-cost backtests below run on this history at both gates. If a fresh container finds no
archive, `nightly.sh` repeats the S3 rebuild (about 25 minutes). The previous-runs API (vintages, `fetch_vintages.py`)
worked with retries after 02:00 UTC, about one minute per request.

The ENTSO-E key is not needed by any nightly step (the live run, the harness and the scorers remove the variable).

## The nightly cycle (`lab/live/nightly.sh`)

```
export LAB_SP=/tmp/lab_sp EPEX_DATA_DIR=/home/user/epex-forecast-data
lab/live/nightly.sh              # D = Berlin date at the coming 00:00 Berlin + 1
lab/live/nightly.sh --dry-run    # everything, but nothing pushed (forecast in $LAB_SP/live/dry/<D>, export to a clone)
```

Steps and budgets (each process at most 20 minutes; the whole cycle well inside an hour):

1. **Prepare** (cold: ~15 min with the weather archive, ~40 min if the weather must be rebuilt from S3; warm: ~1 min): environments if missing, data repository `pull --ff-only`, restore of the
   weather history and IFS archive, `bootstrap_stores.py --parts prices,generation,gas`, `mosmix_log.py`.
2. **Forecast** (dry run 2026-12-08: fetch 549 s, of which ~7 min is the S3 grid previous-runs file; all five forecasts in parallel 341 s; ~15 min in all): `timeout 1500 live_forecast.py --day D`. Hard stops: shadows (`matched`, `matchedifs`,
   upstream) at gate − 15 min, the team members (app, champion) at gate − 8 min, so a late start still issues.
   **Standing rule (coordinator, 2026-12-09): at the gate, use what is published, and label what is missing.**
   D-1's TSO day-ahead wind and solar usually appear on energy-charts on the evening of D-2 (12-08: by 21:22 UTC), but on
   12-09 they were still missing at 22:30 UTC. If the run aborts only because they are missing, `nightly.sh` refetches
   every 8 minutes while a full run can still finish (until about deadline − 32 min), then issues on the newest
   snapshot with `live_forecast.py --skip-fetch --tso-through-d2`: every run (app, champion, shadows, upstream) gets the
   same reduced input set, TSO figures through D-2 23:45. The input log carries `checks.TSO_fallback` and the note opens
   with "TSO wind/solar through D-2 23:45 only: late publication". The series are never patched in later. If a run fails
   under the fallback, whatever ran is issued and the team forecast follows the usual policy fallbacks. Any other abort
   is not retried by the script; the 23:30 Berlin watchdog reruns the cycle.
   **Neighbour-zone prices** (coordinator, 2026-12-18). On 12-18 energy-charts answered 404 for NL's prices of D-1, and
   the champion, both shadows and upstream stopped at the leak check, which wants every zone's prices to end exactly at
   the cutoff. Now, if a zone other than DE ends before the cutoff but is complete for D-2, `live_forecast.py` fills its
   missing D-1 quarter hours with its D-2 price at the same local quarter hour, in the run's snapshot
   (`$LAB_SP/live/<D>/stores`) only, never in the persistent stores, so the next fetch still asks for the real day. DE is
   never filled, a zone that lacks D-2 as well is left as it is (the runs then stop as before), and the leak check and
   every other input check stay strict. The input log carries `checks.neighbour_price_hold` and `inputs_held` (next to
   `runs_ok`, which stays a dict of booleans), the note opens with "Neighbour-zone prices held: <zones>", every forecast
   CSV header says which zones were held, and `nightly.sh` prints the held zones on its `runs_ok` line.
   `--no-hold-neighbour-prices` turns the fill off. Test: `tests/test_lab_neighbour_hold.py`.
   **Publication-time record** (coordinator, 2026-12-10): `lab/live/tso_pubtime.py --day <D-1>` appends to
   `docs/live/tso_pubtime.csv` how many quarter hours of D-1 energy-charts and SMARD serve for each TSO series (counts and
   times, no values). `nightly.sh` calls it at the start of the cycle and after the issue; the session runs it again at
   the watchdog and commits the file with the evening's evaluation.
3. **Issue before the gate**: `export_data.py --part forecast --commit`, push the data repository to `main`, then commit
   `docs/live/<D>.md` to the lab's `main` and push. A forecast pushed after the deadline is still issued, but its
   record must say so (the evening's summary and the note). **Pushes** (2026-12-23, after research commits on data main
   made every plain retry fail while the log said the forecast was out): each push gets up to four tries with
   `git pull --rebase --autostash` before every retry and a final push after the fourth (both repositories only gain files, so a rebase over others' commits is safe),
   and the log keeps three lines apart: "exported (committed locally)", "pushed and verified on origin/main"
   (`forecasts/<D>/SHA256SUMS` on `origin/main` is the same blob as the local one) and "PUSH FAILED ... NOT on
   origin/main". "issue done" is logged only after that check; otherwise the line is "ISSUE NOT CONFIRMED". The lab note
   and the scores push are handled the same way. No session pushes to either `main` between 21:30 and 23:30 UTC
   (coordinator, 2026-12-23). Test: `tests/test_nightly_push.py`.
4. **Score** (after the issue): prices of D-1 (`score_live.py --part prices`; D-1's auction cleared at noon today) and
   the residual load of today's date (`--part rl`; its TSO day-ahead figures are complete). Exports `--part scores`
   only (`scores/<D>/`, `scores/scores.csv`, append only); never `forecasts/`.
5. **Evaluate**: `eval_day.py --day <D-1>` prints MAE by window (00-06, 06-10, 10-16, 16-21, 21-24 local) for team,
   champion, upstream, naive and the shadows, the champion's residual-load error, and the rolling 7- and 28-day means.
   The session writes `docs/live/eval_<D-1>.md` and one line of `docs/SCOREBOARD.md` from it, in prose, and sends the
   coordinator a short summary. The model and the policy are not changed here (that is EPEX META's job).

If the fetch fails outright: rerun `live_forecast.py --skip-fetch --out DIR` on an earlier snapshot (`DIR` holding
`stores/` and `fetch_log.json`). See `docs/LIVE.md` for the fallbacks.

## Proposal for META: keep each night's weather inputs for exact replays (not in force)

CF-PANEL (2026-12-24) found that a live day cannot be replayed exactly elsewhere: rebuilding the weather rows from S3
moves the trees by up to 1.1 ct/kWh. What exists and what it costs, measured on the snapshots of 12-10 to 12-25:

- DAILY's scratch already keeps every issued snapshot (`$LAB_SP/live/<D>/`): the stores exactly as the runs read them,
  the raw S3 fetch files (`s3_weather_*.parquet`, `grid_prev_live.parquet*`) and the logs. That is 63 to 64 MB a day,
  1.9 GB for the 19 days so far, so 30 days cost about 2 GB of scratch. Replays inside this session are exact already;
  the snapshots of 12-20 and 12-21 were replayed that way. But scratch belongs to this one session and is lost if its
  container is rebuilt, and other sessions cannot read it.
- Most of a snapshot is history the data repository already holds or must never hold. Its weather stores are 58 MB,
  nearly all of it rows that are also in `inputs/weather/`, and its price stores may not leave scratch. The rows that
  only the night's fetch has are the ones from about D-4 on. For all nine weather stores together they come to 0.56 MB
  as zstd parquet (8,712 rows for D = 12-25). Adding the raw S3 fetch files (1.8 MB) gives about 2.4 MB a night, or
  about 70 MB for 30 days.

Proposal: after each issue, export these weather rows from D-4 on, together with the night's raw S3 fetch files, under
`inputs/weather_live/<D>/` in the data repository, with an allow-list entry in `export_data.py`. A replay would then use
the archive for the older rows and this tail for the rest. The export would hold weather only, never prices. Before this
is adopted, two things need checking:

- whether the archive's settled rows before D-4 equal the live store's rows (the archive is rewritten as the previous
  month fills);
- whether a replay built from archive plus tail reproduces an issued run to the last digit, in the way the 12-21
  control run reproduced the issued trees to 5e-5 from the full snapshot.

Until META decides, nothing is exported: DAILY keeps the full snapshots in scratch for at least 30 days and can run a
replay for any session that asks.

## The team forecast and the policy

The issued team forecast A is built by EPEX META's code, `lab/policy/apply.team_forecast(all_df, D)` on the night's
`forecast_<D>_all.csv` (interface: `docs/META_PROCEDURE.md`, last section). The nightly run never reads
`lab/policy/active.json` itself. `lab/live/policy_run.py` runs META's function in a separate process with a 60 s limit
and withholds the columns of any run that failed that night. Inside META's code, the resolver takes the active policy,
else the policy in force from `lab/policy/history/`, else the built-in champion policy, and a window whose components
are missing falls back to `champion.blend`, then `app.blend`. If the policy process itself fails or returns an unusable
series, the team forecast is the frozen champion, else the app. `team_forecast_<D>.csv` keeps its layout: `blend` is A,
`source` is `policy:<policy_id>`, the member columns are the champion's. The input log has a `policy` block
(`policy_id`, `policy_sha256`, the resolver's provenance, the weights used per window, the fallbacks), and the same
block plus the policy itself is written as `policy_<D>.json`, hashed in `SHA256SUMS` and exported with the forecast.
The champion, upstream and naive keep running as frozen comparators whatever the policy does. The run uses the lab's
`main` as it stands at the start of the cycle (the session checks out and pulls `main` before `nightly.sh`, never
during it).

Scoring: `score_live.py --part prices` scores `team_forecast_<D>.csv` as well, with the same MAE. The price row of
`scores.csv` gets `team_blend` and `policy_id` at the end (the header is extended once; existing columns are unchanged).

## What changed with the midnight gate (harness, `lab/harness/faithful_bt.py`)

- `--gate midnight|noon` (env `FAITHFUL_GATE`, default `midnight`): the gate is D-1 00:00 Berlin (DST-aware,
  `gate_of`). With `noon` the code path and the npz meta are those of 37978d1.
- Prices, TSO figures and gas are still cut at D-1 23:45 local: D-1's auction clears at noon on D-2, D-1's TSO day-ahead
  figures are published on D-2, and THE serves gas day D-1 ("tomorrow") on the afternoon of D-2 (seen 16:44 UTC on
  2026-12-07 for gas day 12-08). The live run logs `gas_day_D-1_present` and aborts if D-1's TSO figures are incomplete,
  so each night adds evidence for the cut.
- Weather: archive up to the gate, previous-runs vintages after it. With the strict rule the slots of D move from
  d1/d2 to d2/d3. The `d1` policy counts days from `run_day_of(D)` = D-2. Leak checks, the IFS publication limit and the
  correction windows read the gate.
- The published-load variants (`published`, `matchedpub`) are refused at the midnight gate: D's TSO load appears on the
  morning of D-1.
- `upstream_bt.py`: backtests at the midnight gate use the working-tree harness and need `UPSTREAM_CHAMP_DIR` (the
  champion's midnight npz); `FAITHFUL_GATE=noon` keeps the pinned 37978d1 harness.

## Checks after any change to `lab/` or `predictor/`

- `$LAB_SP/venv/bin/python -m pytest tests`
- the champion backtest of one day at the **old** gate must stay bit-identical:
  `OMP_NUM_THREADS=1 $LAB_SP/tsvenv/bin/python lab/harness/faithful_bt.py --gate noon --days 2026-10-14 --rl-variant base --torch-threads 1 --out DIR`
  against the stored reference. **The original reference file was lost:** the fork's stored champion backtest
  (`$LAB_SP/faithful/out_strict`) lived only in the old session's scratch, which is gone since 2026-12-07. The
  substitute (accepted by the coordinator, 2026-12-07): a run of the pinned `lab/upstream/faithful_bt_37978d1.py` on the
  same rebuilt inputs is the reference, the working-tree `--gate noon` output must equal it array by array on two runs,
  and its 2026-10-14 MAE is compared with the recorded figure.
- `lab/live/nightly.sh --dry-run`.

## Proxies: why the app's Nord Pool test fails in proxied containers

The app's stores use `aiohttp.ClientSession()`, and aiohttp ignores `HTTPS_PROXY` unless the session is created with
`trust_env=True`. The app does not set it. In a container that reaches the internet only through a proxy, every request
of the app itself fails; the Nord Pool integration test (`tests/test_pricestore.py::TestPriceStoreNordPoolIntegration`)
is where this shows. `live_fetch.py`, `score_live.py` and `bootstrap_stores.py` replace `aiohttp.ClientSession` with a
subclass that sets `trust_env=True` before they import the app; their `urllib` requests honour `HTTPS_PROXY` natively.
