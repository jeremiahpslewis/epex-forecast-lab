# Migration from the fork (2026-12-02)

## Source and method

- **Source:** fork jeremiahpslewis/EpexPredictor, branch `claude/eager-fermat-vyfgf0`, commit
  `489a6b830f2f21c0d593a10b2da67a35bd799a58` (489a6b8). The fork's newest upstream commit is b3nn0/EpexPredictor
  `9c0c17c`.
- **Method:** files were copied as a fresh tree from `git archive 489a6b8`. The fork's history was not carried over:
  no subtree, filter-repo or patches.
- **Fork unchanged:** the fork was not modified by this migration. Its scheduled live run committed 9e670f4 at 09:28 UTC
  on 2026-12-02 (the D = 2026-12-03 note and a SCOREBOARD line). That commit is after 489a6b8 and is not included here.
- **Recovering a file:** anything listed below as left behind can be recovered from the fork at 489a6b8 under the path
  given.

## What was migrated

| lab path | fork path (489a6b8) | change |
|---|---|---|
| `predictor/` (24 files), `tests/` (18), `requirements.txt`, `requirements-timestral.txt`, `LICENSE` | same | none (byte-identical, checked with `diff -r`) |
| `lab/harness/faithful_bt.py` | `research/coupled-auction/io_min/faithful/faithful_bt.py` | path header |
| `lab/harness/common.py` | `research/coupled-auction/io_min/distill/common.py` | trimmed to `day_mae`, `boot`, `paired`, which are byte-identical (see below) |
| `lab/live/live_forecast.py`, `live_fetch.py`, `app_run.py`, `score_live.py`, `score_cache.py`, `naive.py` | `.../io_min/team/E/` | paths |
| `lab/inputs/s3_weather.py`, `mosmix_log.py` | `.../io_min/team/E/` | paths |
| `lab/inputs/ifs_live.py`, `ifs_build.py` | `.../io_min/team/I/` | paths |
| `lab/upstream/upstream_bt.py` | `.../io_min/team/E/upstream_bt.py` | paths, plus a two-line docstring note |
| `lab/upstream/faithful_bt_37978d1.py` | the fork's scratch copy of `faithful/faithful_bt.py` at 37978d1, as used by `upstream_bt.py` (identical to `git show 37978d1:...`) | path header |
| `lab/upstream/fetch_upstream.sh` | new | replaces `git archive 9c0c17c predictor` from the fork's history: a shallow `git fetch` of b3nn0/epexpredictor at the full SHA `9c0c17c6eb6a...` |
| `docs/TEAM_PLAN.md`, `SCOREBOARD.md`, `TRIALS.md`, `LIVE.md`, `UPSTREAM.md` | `.../io_min/TEAM_PLAN.md`, `team/SCOREBOARD.md`, `team/TRIALS.md`, `team/E/LIVE.md`, `team/E/UPSTREAM.md` | verbatim, plus a one-line provenance banner |
| `docs/results/{S,E,I,P,C}/` | `.../io_min/team/<role>/*.md, *.txt` (all role notes, RESULTS, prereg and spec files, fixed day lists) | verbatim |
| `docs/results/faithful/` | `.../io_min/faithful/*.md` (README, EXPECTATIONS, RESULTS, RESULTS_FRESH, RESULTS_MATCHED: the definition of the champion harness and its deviations) | verbatim |
| `docs/results/rl/RESULTS.md` | `.../io_min/rl/RESULTS.md` (cited by `faithful_bt.py` and `faithful/README.md` for the `matched` RL) | verbatim |
| `docs/live/` | `.../io_min/team/E/live/*.md` (hashes and input log of each issued forecast) | verbatim |
| `docs/APP_README.md` | `README.md` (the app's documentation) | verbatim, plus a banner |

### Path map for the verbatim docs

Inside the migrated docs, fork paths read as follows:

| in the docs | in this repository |
|---|---|
| `faithful/faithful_bt.py` | `lab/harness/faithful_bt.py` |
| `team/E/live_forecast.py`, `live_fetch.py`, `app_run.py`, `score_live.py`, `score_cache.py`, `naive.py` | `lab/live/...` |
| `team/E/s3_weather.py`, `team/E/mosmix_log.py`, `team/I/ifs_live.py`, `team/I/ifs_build.py` | `lab/inputs/...` |
| `team/E/upstream_bt.py`; `SP/team/E/upstream/faithful_bt_37978d1.py` | `lab/upstream/...` |
| `distill/common.py` (`common.boot`) | `lab/harness/common.py` |
| `team/<role>/X.md`, `faithful/X.md`, `rl/RESULTS.md` | `docs/results/<role>/X.md`, `docs/results/faithful/X.md`, `docs/results/rl/RESULTS.md` (except `team/E/LIVE.md` and `team/E/UPSTREAM.md`, now `docs/LIVE.md`, `docs/UPSTREAM.md`) |
| `team/E/live/<D>.md` | `docs/live/<D>.md` |
| `TEAM_PLAN.md`, `team/SCOREBOARD.md`, `team/TRIALS.md` | `docs/TEAM_PLAN.md`, `docs/SCOREBOARD.md`, `docs/TRIALS.md` |
| `SP` / `$SP` (the fork session's scratch directory) | `$LAB_SP` |
| any other script named in TRIALS / notes | left behind: fork at 489a6b8, `research/coupled-auction/io_min/<same path>` |

## Code changes (paths only)

These were generated from `diff -u` of each fork file against its lab copy. No other line changed.

- **Scratch directory.** The fork computed `SP = os.environ.get("SP", "<fork session scratchpad>")`, or a bare literal
  in `naive.py`. The lab computes `SP = os.environ.get("LAB_SP", os.path.join(REPO, "scratch"))`, where
  `REPO = <file>/../..` is the checkout root. This applies to `faithful_bt.py`, `faithful_bt_37978d1.py`,
  `live_forecast.py`, `live_fetch.py`, `score_live.py`, `naive.py`, `s3_weather.py`, `mosmix_log.py` and
  `upstream_bt.py`.
- **App on the import path.** `REPO = "/home/user/EpexPredictor"` and `sys.path.insert(0, "/home/user/EpexPredictor")`
  now point at the checkout root (`faithful_bt.py`, the pin, `live_fetch.py`, `app_run.py`, `score_live.py`,
  `s3_weather.py`, `mosmix_log.py`).
- **Passing the scratch path to child processes.** Children used to get `SP=SP` in their environment. They now get
  `LAB_SP=SP`:
  - `live_forecast.py` sets it in its own environment and for the app, harness, IFS and upstream jobs;
  - `live_fetch.py` sets it for `s3_weather.py`;
  - `ifs_live.py` and `ifs_build.py` still take the scratch path as `argv[1]`, and now export it as `LAB_SP` for
    `s3_weather`.
- **Paths between scripts:**
  - `live_forecast.py` finds the harness at `lab/harness/faithful_bt.py` (was `../../faithful/`), the IFS step at
    `lab/inputs/ifs_live.py` (was `../I/`) and upstream at `lab/upstream/upstream_bt.py` (was `team/E/`).
  - `live_forecast.py` writes its record note to `docs/live/` (was `team/E/live/`).
  - `live_fetch.py` runs `lab/inputs/s3_weather.py`, still with `-I`.
  - `ifs_live.py` and `ifs_build.py` import `s3_weather` from their own directory (was `team/E`).
  - `naive.py` and `score_cache.py` import `common` from `lab/harness` (was `../../distill`).
  - `upstream_bt.py` loads the live harness from `lab/harness/faithful_bt.py`. Its backtest harness is
    `lab/upstream/faithful_bt_37978d1.py`, which was in the fork's scratch (`SP/team/E/upstream/`).
- **Usage lines in two docstrings** were updated (`live_forecast.py`, `mosmix_log.py`).

### `common.py`

- **Kept, byte-identical:** `day_mae`, the module-level `_rng = np.random.default_rng(0)`, `boot` and `paired`. The lab
  imports only `boot` (`naive.py`, `score_cache.py`). The RNG is seeded once at import as before, so intervals are
  unchanged.
- **Removed:** `struct_member`, `series_to_grid` and `load_members`, the loaders of the pre-team distillation study.
  - They imported `market1` from `research/market-model/exp`, which was left behind.
  - They read another session's scratch (`.../1711225d-.../scratchpad/e11`) and pre-team arrays in `SP/out`.
  - Their module-level `sys.path` insert and two path constants went with them.

## Scratch inputs the lab reads, and who produced them

The lab code reads these from `$LAB_SP`. The layout is the fork's, unchanged. Several producers were left behind: the
existing scratch holds their outputs, but a new machine cannot rebuild them from this repository alone.

| `$LAB_SP/...` | read by | produced by | producer migrated? |
|---|---|---|---|
| `tsvenv/`, `omvenv/`, `venv/` | all | set up by hand in the fork session | no script exists; the requirements are in `requirements*.txt`, and `omvenv` needs `omfiles`, `fsspec`, `s3fs` and `pyproj` |
| `live_data/` | `faithful_bt.py` (backtest source stores) | the app's store classes, copied on 2026-11-18 (`faithful/fetch_fresh.py` docstring) | no |
| `faithful/stores`, `faithful/stores_fresh` | `faithful_bt.py` (working copies) | `faithful_bt.py` itself, copied once from `live_data` / `fresh_data/stores` | yes |
| `faithful/out_strict`, `faithful/out_fresh_strict` (stored champion npz) | `upstream_bt.py` (backtest checks), `naive.py` | `faithful_bt.py` runs of 2026-11-26 | yes (the code) |
| `fresh_data/` (stores, `prev_<zone>.parquet`, `grid_prev.parquet`) | `faithful_bt.py` (`FAITHFUL_FRESH`), `live_fetch.py` (seed), `live_forecast.py` (emergency fill), `naive.py` | `io_min/faithful/fetch_fresh.py` | no |
| `prev_all/`, `prev_d1/`, `prevruns_DE.parquet` | `faithful_bt.py` (strict vintages) | `research/market-model/exp/download_prev_all.py`, `io_min/faithful/fetch_d1.py` | no |
| `dense/points.json`, `dense/prev.parquet`, `dense/hist.parquet` | `faithful_bt.py`, `live_fetch.py` | `research/market-model/exp/dl_dense.py` (`points.json`, `prev.parquet` d1..d3 from 2026-08-25) and `dl_dense2.py` (`hist.parquet`, latest + d2 from 2025-10-01) | no |
| `ifs_hist/` | `faithful_bt.py` (`matchedifs`) | `lab/inputs/ifs_live.py` (seeded from `team/I/ifs`, built by `lab/inputs/ifs_build.py`) | yes |
| `s3cache/` | `s3_weather.py` | `s3_weather.py` (`cellmap.json` by `team/E/s3_validate.py`, optional) | yes (`s3_validate.py` no) |
| `live/stores`, `live/<D>/` | live pipeline | `live_fetch.py`, `live_forecast.py` | yes |
| `mosmix/` | none (log only) | `lab/inputs/mosmix_log.py` | yes |
| `upstream/predictor`, `team/E/upstream/pkg/upredictor` | `upstream_bt.py` | `lab/upstream/fetch_upstream.sh` | yes (new) |
| `team/E/upstream/bna/page_20261201.html` | `upstream_bt.py` (`UPSTREAM_GAS=bnetza` sensitivity run only) | fetched by hand on 2026-12-01 | no |
| `entsoe/key` | nothing in the lab (the harness and live runs remove the ENTSO-E variable) | the user | never copied |

## What was left behind (and why)

The test for each item was whether the live lab needs it or whether it documents a result. Everything below is in the
fork at 489a6b8.

| fork path | files | reason |
|---|---|---|
| `research/market-model/` | 471 | Dead research: the market-model experiments behind the app's market route. Their conclusions are in `docs/APP_README.md`. Some scratch inputs above were produced there. |
| `research/coupled-auction/*.py`, `README.md`, `STATE.md`, `notes/` | 42 + 6, 12 of them PNGs | The two-zone structural auction model, its figures and notes. Not used by the app or the harness. |
| `research/coupled-auction/io_min/*.py`, `*.md`, `worked_results.json` | 48 | The 2-zone / 11-zone IO-min model, its fits, benchmarks and protocols (`RESULTS_ENSEMBLE.md`, `ELEVEN_ZONE_*`, `MODEL_WRITEUP.md`, ...). Predates the team plan. `docs/results/faithful/EXPECTATIONS.md` cites `RESULTS_ENSEMBLE.md` once, for history only. |
| `research/coupled-auction/io_min/prereg/` | 8 | Protocols of the structural model (OOS, ensemble, outage). |
| `research/coupled-auction/io_min/distill/` (except `common.py`) | 14 | Pre-team distillation study. |
| `research/coupled-auction/io_min/rl/` (except `RESULTS.md`) | 9 | The study scripts behind the `matched` RL. The method lives in `faithful_bt.py`; the results are in `docs/results/rl/RESULTS.md`. |
| `research/coupled-auction/io_min/faithful/` `fetch_fresh.py`, `fetch_d1.py`, `score_faithful.py`, `score_variants.py` | 4 | Data producers and scorers of the 61 / fresh18 backtests. Outside the import closure. Their outputs are in scratch (table above). They are candidates to bring over once the walk-forward is rebuilt in the lab. |
| `team/S/*.py`, `team/I/*.py` (except `ifs_live.py`, `ifs_build.py`), `team/P/*.py`, `team/C/*.py`, `*.sh` | 2 + 11 + 10 + 15 | Scripts of individual trials (sizing, oracle bounds, pivotal supplier, wind boosters, ICON/IFS lab, tree and market screens, Timestral variants, stacking). They are all dropped, closed or bounds in `docs/TRIALS.md`, and their results are in the notes under `docs/results/`. |
| `team/E/` `fetch_wf16.py`, `wave_wf16.py`, `sample_days.py`, `stage_check.py`, `s3_validate.py`, `upstream_manual.py`, `upstream_score.py` | 7 | Walk-forward preparation (not run yet; the plan is `docs/results/E/WALKFORWARD_PLAN.md`, the day lists are in `docs/results/E/`), one-off checks, and the scorer of the E-upstream backtest (its result is `docs/UPSTREAM.md`). Not in the live or harness closure. |
| `team/.gitignore`, `research/conftest.py` | 2 | Fork-specific. |
| `Dockerfile`, `compose.yaml`, `proxmox/`, `.github/workflows/docker-publish.yml` | 5 | Deployment of the app (container, Proxmox LXC). The lab does not need it to run, and the app is deployed from the fork. |
| `.github/workflows/pytest.yaml` | 1 | CI for the app's tests. Left out so nothing runs on push before review. Easy to add. |
| `.vscode/` | 2 | Editor settings. |

## Things to know

- **`faithful_bt.py` default output.** Without `--out` it writes to `$LAB_SP/faithful/out_<vintage>`. That is the stored
  champion backtest.
- **`live_forecast.py` record note.** It writes its note into the checkout (`docs/live/<D>.md`, or `dry_<D>.md` for a
  dry run). Commit the live notes; delete the dry ones unless they record something.
- **IFS step with `--skip-fetch`.** `ifs_live.py` (the `matchedifs` input) reads the public S3 bucket and tops up
  `$LAB_SP/ifs_hist` even with `--skip-fetch`. A dry run without network needs `--no-matchedifs`.
- **`upstream_bt.py` checks the upstream extract.** It asserts that the extract sits under
  `$LAB_SP/upstream/predictor/`. Run `fetch_upstream.sh` with the same `LAB_SP`.

## Verification (2026-12-02)

All runs used `LAB_SP` set to the fork session's existing scratch, with outputs in fresh directories under
`$LAB_SP/mig/eq/`, and `PYTHONPYCACHEPREFIX` pointing into scratch. "Export" means a pristine `git archive 489a6b8` of
the fork, run from scratch, not from the fork's checkout.

- **App files.** `predictor/`, `tests/`, `requirements*.txt` and `LICENSE` are identical to the fork: `diff -r`, plus
  `git ls-files -s` against `git ls-tree -r 489a6b8`, compared by blob and mode.
- **Compile.** All 56 Python files compile (tsvenv; the three `lab/inputs` files under omvenv too), and
  `fetch_upstream.sh` passes `bash -n`.
- **Import path.** The lab harness imports `predictor` from this checkout (`predictor.__file__` checked), and no run
  created `./scratch`.
- **Tests.** `venv/bin/python -m pytest tests` gives 233 passed and 1 failed. The failure is
  `tests/test_pricestore.py::TestPriceStoreNordPoolIntegration::test_fetch_full_day`, a live network test: the host
  `dataportal-api.nordpoolgroup.com` cannot be reached from this machine. The export fails the same way (233 / 1).
- **Upstream fetch.** `fetch_upstream.sh` into an empty scratch fetched 9c0c17c, and the result equals the fork's
  extract (`diff -r`). On the existing scratch it reported "already equals" and changed nothing.
- **`naive.py` and `score_cache.py`.** The lab and the export were run on the same stored npz, `score_cache.py` with
  champion `out_strict` against challenger `out_strict_rlmatched`. Their stdout is byte-identical, including the
  bootstrap intervals, so the trimmed `common.py` is equivalent.
- **Live path, `live_forecast.py --day 2026-12-02 --skip-fetch --dry-run --no-matchedifs`.** It ran on a copy of the
  issued 12-01 morning snapshot (`live/2026-12-02`: stores, `fetch_log.json`, `grid_prev_live`). Forecast phase 379 s,
  exit 0.
  - `champion`, `matched` and the team forecast: the CSV data rows are identical to the issued 2026-12-02 files.
  - `champion`, `matched` and `upstream` npz arrays are bit-identical to the fork's dry run on the same snapshot
    (`live/dry/2026-12-02_up_final`: 32 / 48 / 3 arrays). The meta differs only in timings, and for upstream in the
    harness path and the output directory.
  - `upstream`: the CSV data rows are identical to `up_final`.
  - `app` depends on the wall clock: its training window is `now - 540 d`. Its blend differs from the issued file by up
    to 0.387 ct/kWh, which is the same size as the fork's own rerun (`up_final` vs issued: 0.447).
  - The app was therefore run once more, from the lab and from the export at the same time on two copies of the
    snapshot (`app_run.py --torch-threads 1`). The npz arrays are bit-identical (5 of 5).
- **`matchedifs`.** `faithful_bt.py --rl-variant matchedifs` ran in live mode on the same snapshot, with `up_final`'s
  `ifs_live.parquet` and `ifs_live.json` and a frozen copy of `ifs_hist`, once from the lab and once from the export. The
  arrays are bit-identical lab vs export (39 of 39), and also bit-identical to `up_final`'s matchedifs npz.
- **`upstream_bt.py` backtest mode, which loads the vendored pin `faithful_bt_37978d1.py`.** One day, 2026-10-14,
  `OMP_NUM_THREADS=1`.
  - The arrays (`idx`, `upstream`, `actual`) are bit-identical to the stored `team/E/upstream/out_61/2026-10-14.npz`.
  - Against the export the meta is also identical, apart from timings.
  - Against the stored file the meta also lacks `gas_source`, which the fork added after that run.
- **Champion backtest (FAITHFUL base, strict).** One day, 2026-10-14, `--rl-variant base`, strict, `--torch-threads 1`, `OMP_NUM_THREADS=1`. The lab and the export
  ran in parallel from 09:51 UTC, after the scheduled live run had finished, and took 4.5 min.
  - **Lab vs export:** bit-identical, 32 of 32 arrays. The meta differs only in timings.
  - **Lab vs the stored `faithful/out_strict/2026-10-14.npz`**, written on 2026-11-26 at 08:08 by the harness of that
    morning:
    - `timestral`, `actual`, `idx`, `rl_timestral`, `rl_true` and `weather_k_DE` are bit-identical;
    - `trees`, `market`, `core`, `issued` and `rl_trees` differ by at most 1.5e-13 (thread or summation order);
    - `rl_mixed` differs by up to 0.573 GW. The issued forecast is equal to 5e-14 all the same.

    The export reproduces the lab exactly, so this difference predates the migration. It most likely comes from the
    harness changes after that run (bbf4cd7 and later), and is not explained here.
  - The lab writes 19 more arrays, for the RL variants, which the stored file predates.
- **Not executed:** `live_fetch.py`, `s3_weather.py`, `ifs_live.py`, `ifs_build.py`, `mosmix_log.py` and
  `score_live.py`. They need the network, and `score_live.py` also appends to the shared `scores.csv`. They are compiled
  and their import paths were traced, but a lab live run (or a fetch into a separate `LAB_SP`) is their first real
  test.
