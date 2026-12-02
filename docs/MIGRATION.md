# Migration from the fork (2026-12-02)

## Source and method

- **Source:** the fork jeremiahpslewis/EpexPredictor (deleted 2026-12-02), branch `claude/eager-fermat-vyfgf0`, commit
  `489a6b830f2f21c0d593a10b2da67a35bd799a58` (489a6b8). The fork's newest upstream commit is b3nn0/EpexPredictor
  `9c0c17c`.
- **Method:** files were copied as a fresh tree from `git archive 489a6b8`. The fork's history was not carried over:
  no subtree, filter-repo or patches.
- **Fork unchanged:** the fork was not modified by this migration. Its scheduled live run committed 9e670f4 at 09:28 UTC
  on 2026-12-02 (the D = 2026-12-03 note and a SCOREBOARD line). That commit is after 489a6b8; its two additions were
  brought over in round 2 (`docs/live/2026-12-03.md` verbatim, the two SCOREBOARD lines applied as a patch).
- **Recovering a file:** anything listed below as left behind was in the fork at 489a6b8 under the path given. **The fork
  is deleted on 2026-12-02.** After that, a left-behind file can be recovered only from a copy the owner kept (for
  example a `git bundle` of the fork); this repository does not hold one.
- **No dependency on the fork.** Nothing in the lab fetches from or imports the fork. Upstream comes from
  github.com/b3nn0/epexpredictor only (`lab/upstream/fetch_upstream.sh`). `predictor/` here is the app itself; changes
  reach `main` by pull request with their forward record.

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
- **App on the import path.** `REPO = "<fork checkout>"` and `sys.path.insert(0, "<fork checkout>")`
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

The lab code reads these from `$LAB_SP`. The layout is the fork's, unchanged. Round 2 brought the input producers over
(`lab/inputs/`, paths converted as in round 1; compiled, not run, because they use quota-limited APIs) and added
`lab/setup_env.sh` for the environments. The stores and the archives they built are still needed as state: the
producers can rebuild the weather archives only as far back as the APIs serve them, and the price stores not at all
from this repository (see `docs/RUNBOOK.md`, persistent state).

| `$LAB_SP/...` | read by | produced by | producer migrated? |
|---|---|---|---|
| `tsvenv/`, `omvenv/`, `venv/` | all | set up by hand in the fork session | yes (round 2): `lab/setup_env.sh` (not run here) |
| `live_data/` | `faithful_bt.py` (backtest source stores) | the app's store classes, copied on 2026-11-18 (`faithful/fetch_fresh.py` docstring) | no (a copy of the app's stores of that day; state, not rebuildable) |
| `faithful/stores`, `faithful/stores_fresh` | `faithful_bt.py` (working copies) | `faithful_bt.py` itself, copied once from `live_data` / `fresh_data/stores` | yes |
| `faithful/out_strict`, `faithful/out_fresh_strict` (stored champion npz) | `upstream_bt.py` (backtest checks), `naive.py` | `faithful_bt.py` runs of 2026-11-26 | yes (the code) |
| `fresh_data/` (stores, `prev_<zone>.parquet`, `grid_prev.parquet`) | `faithful_bt.py` (`FAITHFUL_FRESH`), `live_fetch.py` (seed), `live_forecast.py` (emergency fill), `naive.py` | `lab/inputs/fetch_fresh.py` (was `io_min/faithful/fetch_fresh.py`) | yes (round 2) |
| `prev_all/`, `prev_d1/`, `prevruns_DE.parquet` | `faithful_bt.py` (strict vintages) | `lab/inputs/download_prev_all.py` (was `research/market-model/exp/`), `lab/inputs/fetch_d1.py` (was `io_min/faithful/`) | yes (round 2) |
| `dense/prev.parquet`, `dense/hist.parquet` | `faithful_bt.py` | `lab/inputs/dl_dense.py` (`prev.parquet` d1..d3 from 2026-08-25) and `lab/inputs/dl_dense2.py` (`hist.parquet`, latest + d2 from 2025-10-01), both were in `research/market-model/exp/` | yes (round 2) |
| `dense/points.json` (809 bytes) | nothing since round 2: the 58-point grid is now `lab/inputs/points.json` (byte-identical copy), read by `faithful_bt.py`, `live_fetch.py` and `fetch_fresh.py` | `dl_dense.py` / `dl_dense2.py` still write it to scratch; update the repo copy if the grid ever changes | yes |
| `ifs_hist/` | `faithful_bt.py` (`matchedifs`) | `lab/inputs/ifs_live.py` (seeded from `team/I/ifs`, built by `lab/inputs/ifs_build.py`) | yes |
| `s3cache/` | `s3_weather.py` | `s3_weather.py` (`cellmap.json` by `team/E/s3_validate.py`, optional) | yes (`s3_validate.py` no) |
| `live/stores`, `live/<D>/` | live pipeline | `live_fetch.py`, `live_forecast.py` | yes |
| `mosmix/` | none (log only) | `lab/inputs/mosmix_log.py` | yes |
| `upstream/predictor`, `team/E/upstream/pkg/upredictor` | `upstream_bt.py` | `lab/upstream/fetch_upstream.sh` | yes (new) |
| `team/E/upstream/bna/page_20261201.html` | `upstream_bt.py` (`UPSTREAM_GAS=bnetza` sensitivity run only) | fetched by hand on 2026-12-01 | no |
| `entsoe/key` | nothing in the lab (the harness and live runs remove the ENTSO-E variable) | the user | never copied |

## What was left behind (and why)

The test for each item was whether the live lab needs it or whether it documents a result. Everything below was in the
fork at 489a6b8 (deleted 2026-12-02; see "Recovering a file").

| fork path | files | reason |
|---|---|---|
| `research/market-model/` (except `exp/dl_dense.py`, `exp/dl_dense2.py`, `exp/download_prev_all.py`, brought over in round 2) | 468 | Dead research: the market-model experiments behind the app's market route. Their conclusions are in `docs/APP_README.md`. |
| `research/coupled-auction/*.py`, `README.md`, `STATE.md`, `notes/` | 42 + 6, 12 of them PNGs | The two-zone structural auction model, its figures and notes. Not used by the app or the harness. |
| `research/coupled-auction/io_min/*.py`, `*.md`, `worked_results.json` | 48 | The 2-zone / 11-zone IO-min model, its fits, benchmarks and protocols (`RESULTS_ENSEMBLE.md`, `ELEVEN_ZONE_*`, `MODEL_WRITEUP.md`, ...). Predates the team plan. `docs/results/faithful/EXPECTATIONS.md` cites `RESULTS_ENSEMBLE.md` once, for history only. |
| `research/coupled-auction/io_min/prereg/` | 8 | Protocols of the structural model (OOS, ensemble, outage). |
| `research/coupled-auction/io_min/distill/` (except `common.py`) | 14 | Pre-team distillation study. |
| `research/coupled-auction/io_min/rl/` (except `RESULTS.md`) | 9 | The study scripts behind the `matched` RL. The method lives in `faithful_bt.py`; the results are in `docs/results/rl/RESULTS.md`. |
| `research/coupled-auction/io_min/faithful/` `score_faithful.py`, `score_variants.py` | 2 | Scorers of the 61 / fresh18 backtests. Outside the import closure. (`fetch_fresh.py` and `fetch_d1.py` were brought over in round 2.) |
| `team/S/*.py`, `team/I/*.py` (except `ifs_live.py`, `ifs_build.py`), `team/P/*.py`, `team/C/*.py`, `*.sh` | 2 + 11 + 10 + 15 | Scripts of individual trials (sizing, oracle bounds, pivotal supplier, wind boosters, ICON/IFS lab, tree and market screens, Timestral variants, stacking). They are all dropped, closed or bounds in `docs/TRIALS.md`, and their results are in the notes under `docs/results/`. |
| `team/E/` `fetch_wf16.py`, `wave_wf16.py`, `sample_days.py`, `stage_check.py`, `s3_validate.py`, `upstream_manual.py`, `upstream_score.py` | 7 | Walk-forward preparation (not run yet; the plan is `docs/results/E/WALKFORWARD_PLAN.md`, the day lists are in `docs/results/E/`), one-off checks, and the scorer of the E-upstream backtest (its result is `docs/UPSTREAM.md`). Not in the live or harness closure. |
| `team/.gitignore`, `research/conftest.py` | 2 | Fork-specific. |
| `Dockerfile`, `compose.yaml`, `proxmox/`, `.github/workflows/docker-publish.yml` | 5 | Deployment of the fork's app (container, Proxmox LXC). Replaced in round 2 by the lab's own installer, `install/` (app API plus the operational timers). |
| `.github/workflows/pytest.yaml` | 1 | CI for the app's tests. Left out so nothing runs on push before review. Easy to add. |
| `.vscode/` | 2 | Editor settings. |

## Things to know

- **`faithful_bt.py` default output.** Without `--out` it writes to `$LAB_SP/faithful/out_<vintage>`. That is the stored
  champion backtest.
- **`live_forecast.py` record note.** It writes its note into the checkout (`docs/live/<D>.md`, or `dry_<D>.md` for a
  dry run). It never overwrites an existing note: it writes `<name>_2.md` (and so on) and says so on stderr. Commit the
  live notes; delete the dry ones (they are not part of the record; `dry_2026-11-27.md` was removed in round 2 and
  remains only in the fork's history).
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

    The export reproduces the lab exactly, so this difference predates the migration. Explained in round 2 (below,
    "`rl_mixed` in `out_strict`").
  - The lab writes 19 more arrays, for the RL variants, which the stored file predates.
- **Not executed:** `live_fetch.py`, `s3_weather.py`, `ifs_live.py`, `ifs_build.py`, `mosmix_log.py` and
  `score_live.py`. They need the network, and `score_live.py` also appends to the shared `scores.csv`. They are compiled
  and their import paths were traced, but a lab live run (or a fetch into a separate `LAB_SP`) is their first real
  test.

## Round 2 (2026-12-02, review S)

### Code changes

- **Scratch path resolved.** Every file that computes the scratch path now resolves it:
  `SP = os.path.realpath(os.environ.get("LAB_SP", <checkout>/scratch))` (`ifs_live.py` and `ifs_build.py`:
  `os.path.realpath(sys.argv[1])`). The default is unchanged. This covers the pinned `faithful_bt_37978d1.py` too
  (that one line only).
- **`live_forecast.py` guard.** It exits with a message if `$LAB_SP/tsvenv/bin/python` is missing, and warns on stderr
  if the fork's `SP` is set but `LAB_SP` is not. It never overwrites an existing `docs/live/<D>.md` (see above).
  Nothing else changed in its behaviour.
- **The 58-point grid in the repository.** `lab/inputs/points.json` is a byte-identical copy of `$LAB_SP/dense/points.json`
  (809 bytes, checked with `cmp`). `faithful_bt.py` (`check_grid_points`), `live_fetch.py` (`grid_prev_runs`) and
  `fetch_fresh.py` read the repository copy; there is no fallback to scratch. The pinned `faithful_bt_37978d1.py` still
  reads `$LAB_SP/dense/points.json`, as it did.
- **Input producers** in `lab/inputs/`: `dl_dense.py`, `dl_dense2.py`, `download_prev_all.py` (from
  `research/market-model/exp/`), `fetch_fresh.py`, `fetch_d1.py` (from `io_min/faithful/`). Paths converted as in
  round 1 (`REPO`, `LAB_SP` with `realpath`, `sys.path` to the checkout, the grid as above); no other line changed.
  They were compiled, not run.
- **`lab/setup_env.sh`** builds `tsvenv`, `omvenv` and `venv` with uv (Timestral at the commit pinned in
  `requirements-timestral.txt`; `--weights` downloads the Timestral weights into the Hugging Face cache). Checked with
  `bash -n` only.
- **`lab/upstream/fetch_upstream.sh`** now puts upstream's `LICENSE` next to the extract whenever it is missing, also on
  an existing extract, and fails if a present `LICENSE` differs from upstream's.
- **`lab/live/export_data.py`** (new): copies one day from scratch into a data-repository checkout by allow-list, in
  two parts (`forecast` before the gate, `scores` after scoring). See its docstring and `docs/RUNBOOK.md`.
- **`install/`** (new): installer for a Proxmox LXC (community-scripts style) and for a plain Debian/Ubuntu host. See
  `README.md`, "Install".

### `rl_mixed` in `out_strict` (explains the 0.573 GW above)

- In the 62 files of `$LAB_SP/faithful/out_strict` (written on 2026-11-26 between 07:09 and 08:52 UTC; 61 backtest days
  plus 2026-11-08), the last three slots of `rl_mixed` (93–95; 97–99 on the 100-slot DST day) equal `rl_timestral`
  exactly. Checked again in round 2: all 62 files, and in none of the 18 files of `out_fresh_strict`. (Slot 0 equals
  `rl_timestral` in both directories; that is by construction and not part of this issue.)
- **Cause.** The harness of that morning asked `timestral.inputs(..., D[-1])`, so the tree residual load it mixed with
  was missing (NaN) on the last three slots, and the mix fell back to Timestral there. bbf4cd7 (2026-11-26 10:20 UTC)
  widened the range to `D[-1] + 3 h`. `out_fresh_strict` was written after that and is unaffected.
- **Effect.** Prices are unaffected (the issued forecast of the 2026-10-14 rerun equals the stored one to 5e-14). Any
  `rl_mixed` MAE on the 61 days computed from `out_strict` is off on 3 of 96 slots.
- **Do not regenerate `out_strict`.** `upstream_bt.py` checks its backtest staging against it. The directory has 62
  files, including 2026-11-08.

### Open items that need the owner's approval

- **(B2) `matched` / `matchedifs` d2 history: fixed 2026-12-02 (owner-approved harness change).**
  - **The problem:** `load_d2_history` did not accumulate the daily `grid_prev_live` files, so these shadows would have
    lost training history from about D = 2026-12-08.
  - **The fix:** `lab/live/grid_hist.py` keeps `$LAB_SP/dense/grid_prev_hist.parquet`. `live_fetch.py` adds each
    morning's file to it, using Open-Meteo API fetches only and only rows up to the fetch time + 24 h. Later rows still
    change between fetches: two API fetches agree exactly up to about fetch + 41 h. The first stored value wins.
  - **How the harness uses it:** only in live mode, and only to fill cells that the static files and the morning's file
    lack. Every forecast that was possible before is therefore unchanged: the 12-03 replay is bit-identical.
  - **Seeding:** from the live directories of 11-29, 12-01 and 12-03. The 12-02 directory was skipped because its file
    came from S3. The history covers 2026-11-21..12-03 09:00 UTC with no gap.
  - **Effect on the records:** both shadows' forward records from D = 2026-12-04 run on the corrected history, noted in
    `docs/TRIALS.md`.
- **(B3) Emergency weather fill.** `emergency_weather` in `live_forecast.py` fills from `prev_<zone>.parquet` in
  `$LAB_SP/fresh_data`, which ends on 2026-11-28. It gets staler every day until `fetch_fresh.py` is rerun or the fill
  reads the live snapshots.
- **(P5) One bad response can overwrite stored history.** `DataStore._update_data` (`predictor/model/datastore.py`) does
  `df.combine_first(self.data)`: every row of a new response replaces the stored row, also outside the range that was
  asked for and also with implausible values. Not changed now, because it touches the training data of every member.
  Proposed fix: clip each response to the requested `[rstart, rend]` before merging, and drop values outside the same
  bounds as the live checks (prices -50..400 ct/kWh, wind 0..200 km/h, radiation 0..1400 W/m², temperature -50..60 °C),
  logging what was dropped; then show bit-identity on the backtest and a dry run before merging.
- **(B7) `scores.csv` is not fit to be the judge's input.** The residual-load rows sit under the price header (see the
  data repository's README), `matchedifs` and upstream have no columns, and 2026-11-29 rl appears twice. A long-format
  table (day, part, run, member, metric, value, scored_utc) is planned for phase 2.

## Security review (S, 2026-12-02)

The fork is deleted, so `predictor/` here is the app and its fixes go in directly. No fix changes a forecast; the
equivalence checks after all fixes are in "Verification (round 2)" below.

### `predictor/` and `tests/` (they are no longer byte-identical to 489a6b8)

- **P1** `predictor/model/redact.py` (new): `redact()` replaces `securityToken=`, `token=`, `api_key=` values by `***`;
  `describe_exception()` gives the class name and the redacted text. Used for every logged exception in
  `pricestore.py` (energy-charts, ENTSO-E, Nord Pool) and `entsoedatastore.py`.
- **P2** `EntsoePandasClient(..., timeout=60)` in both ENTSO-E clients; `weatherstore.py` uses
  `aiohttp.ClientTimeout(total=120)` for the Open-Meteo session.
- **P3** `/eval_plot`: one training at a time (`asyncio.Semaphore(1)` in `EvalPlotCache`), range and cache key snapped
  to whole UTC days, LRU cap of 32 entries (an entry still training is never evicted), `width`/`height` at most 4096,
  rendering in `asyncio.to_thread` under a lock (pyplot is not thread-safe).
- **P4** query bounds on `/prices` and `/prices_short`: `hours` in [-1, 9600], `surcharge` and `fixedPrice` in
  [-1000, 1000] ct/kWh, `taxPercent` in [-100, 1000], no NaN or infinity (422); `startTs` within [now - 400 d,
  now + 30 d] (400).
- **P6** a Timestral model that is not in `TESTED_REVISIONS` is never loaded as "latest": `from_env` logs an error and
  switches Timestral off unless `EPEXPREDICTOR_TIMESTRAL_REVISION` is set, and `_load` raises. The deployed
  `mistralai/Timestral-123M` keeps its tested revision.
- **Tests:** `tests/test_security.py` (new: redaction with a dummy token, both ENTSO-E log paths, the client timeouts,
  query bounds, cache key snapping, LRU cap, one training at a time). `tests/test_timestralblend.py`: the test that an
  unknown model loads the latest revision is replaced by tests that it is refused without a revision and accepted
  with one; `test_residual_load_can_be_switched_off` now sets a revision for its stand-in model.

### `lab/`

- **L1** `score_live.py` and `upstream_bt.py` remove `EPEXPREDICTOR_ENTSOE_API_KEY` from their environment at the top, as
  `live_fetch.py`, `app_run.py` and `faithful_bt.py` already did.
- **L2** `live_forecast.py`: every child (fetch, IFS, app, champion, matched, matchedifs, upstream) starts in its own
  session and is stopped by process group (SIGTERM, then SIGKILL after 2 s); a SIGTERM/SIGINT handler kills all
  children and releases the lock; the lock holds the PID, and a lock whose PID is dead is taken over as stale (a lock
  without a PID is refused). `live_fetch.py` does the same for its `s3_weather.py` children. `docs/LIVE.md` carries the
  correction of its lock claim.
- **L3** `lab/env/{tsvenv,omvenv,venv}.lock.txt`: hash locks of exactly the installed versions (`uv pip freeze` →
  `uv pip compile --generate-hashes`; 120 / 25 / 132 pins). `lab/setup_env.sh` installs them with `--require-hashes`,
  then Timestral from its git pin with `--no-deps`. Note: the installed `torch` is PyPI's default (CUDA) build, so the
  lock pins it and its `nvidia-*` wheels.
- **L4** `lab/live/labutil.py` (new): `clean_err()` (class name, redaction of credentials and of the ENTSO-E key, a
  character whitelist, a length cap) for every error text that enters `fetch_log.json` or the input log.
  `export_data.py` refuses a file that contains the key or `securityToken=`, `token=`, `Authorization`.
- **L5** `export_data.py`: no symlinks on the destination path, `O_NOFOLLOW` writes, a 20 MB cap per file, a fixed
  MOSMIX column list (also enforced in `mosmix_log.py`), IFS partitions append only before the issue day's month. The
  data repository's `.gitignore` is deny-by-default.
- **L6** value bounds: the input log records out-of-range values in the snapshot stores (`checks.value_bounds`: prices
  outside -50..400 ct/kWh, wind 0..200 km/h, radiation 0..1400 W/m², temperature -50..60 °C); a forecast outside
  -50..400 ct/kWh counts as failed (team fallback as for any failure).
- **L7** atomic writes (temp file, then `os.replace`) for `weather_fetch_times.json` and `fetch_log.json`
  (`live_fetch.py`), the CSVs, input logs, `SHA256SUMS` and the note (`live_forecast.py`), and `score_<part>.md` and
  `scores.csv` (`score_live.py`); an unreadable `weather_fetch_times.json` reads as empty.
- **L8** `ifs_live.py` is started with `-I`.
- **L9** `fetch_upstream.sh` deletes `__pycache__` in the extract before comparing; upstream runs with `-B` and
  `PYTHONDONTWRITEBYTECODE=1`.
- **L10** notes and input logs write scratch paths as `$LAB_SP/...`. The fork session's absolute scratch path was
  replaced by `$SP` (and the fork checkout by `<fork checkout>`) in `docs/live/*.md`, `docs/results/**`, `docs/LIVE.md`
  and this file. In the data repository, the one hashed file with such a path is left unchanged (its README says so).
- **L11** `live_forecast.py` refuses to run when `LAB_SP` resolves inside the checkout; `.gitignore` also ignores
  `**/key`, `*.xml` and `*.tmp`.

## Verification (round 2, 2026-12-02, after all fixes above)

Same scratch as round 1 (`LAB_SP` = the fork session's scratch), outputs in fresh directories under `$LAB_SP/mig/eq3/`.

- **Compile:** all 65 Python files compile (tsvenv; the three `lab/inputs` S3 readers under omvenv too). All shell
  scripts pass `bash -n` and ShellCheck 0.11.0 (no findings).
- **Tests** (`venv`): 262 passed, 1 failed: the live Nord Pool test, because the app's aiohttp sessions do not read
  `HTTPS_PROXY` in this container (`docs/RUNBOOK.md`). Run through a wrapper that sets `trust_env=True` on
  `aiohttp.ClientSession`: 263 passed. (Round 1: 233 tests; the new ones are `tests/test_security.py` and the revision
  tests.)
- **Champion backtest** 2026-10-14, `--rl-variant base`, `--torch-threads 1`, `OMP_NUM_THREADS=1`: 32 of 32 arrays
  bit-identical to the round-1 lab result (`$LAB_SP/mig/eq/bt_lab`); the meta differs only in timings.
- **Live path**, `live_forecast.py --day 2026-12-03 --skip-fetch --dry-run --no-matchedifs` on a copy of the issued
  12-03 snapshot (`stores`, `fetch_log.json`, `grid_prev_live.parquet`), against the issued 12-03 run:
  - CSV data rows identical for `champion`, `matched`, `upstream` and the team forecast;
  - npz arrays bit-identical: champion 32 / 32, matched 48 / 48, upstream 3 / 3 (meta: timings; upstream also the
    harness path and the live directory);
  - the note and the input logs contain no absolute path (`$LAB_SP/...` instead); `checks.value_bounds` is empty.
- **`matchedifs`**, the harness alone (`FAITHFUL_LIVE=1`) on a copy of the 12-03 snapshot with the issued
  `ifs_live.parquet/.json` and a frozen copy of `ifs_hist` (`FAITHFUL_IFS_HIST`, unchanged since the 09:11 run): 39 of
  39 arrays bit-identical to the issued `runs/matchedifs`, and its rounded blend equals the issued CSV.
- **App**, `app_run.py --day 2026-12-03 --torch-threads 1` from this tree and from the unpatched tree (`git archive` of
  the round-1 commit), started in the same quarter hour on two copies of the snapshot: 5 of 5 arrays bit-identical.
- **`export_data.py`** on 2026-12-03 into a throwaway copy of the data repository: the result equals the manual
  catch-up import (`diff -r` of `forecasts/` and `scores/`, `cmp` of the MOSMIX file); a second run writes nothing;
  `--commit` (in another throwaway copy) committed exactly the 22 written paths and left an untracked file alone.
  Refused as intended: `price*`, `*.npz`, `*.gz`, `*.log`, `run_*`, `stores/`, `../`, an unknown name in `SHA256SUMS`,
  a tampered hash, a different existing destination, a non-append `scores.csv`, `token=` / `securityToken=` text, a
  fake key from a fake `entsoe/key`, a 21 MB file, a symlinked destination directory and an extra MOSMIX column. The
  IFS partitions of the months before December written from the current archive are byte-identical to the converted
  snapshot; only December differs.
- **Locks and guards:** a lock with a dead PID is taken over (and released on exit), a lock held by a live PID and a
  lock without a PID are refused, `LAB_SP` inside the checkout is refused, a missing `tsvenv` gives a clear message, and
  `SP` without `LAB_SP` warns. The signal path (SIGTERM to the run) was not exercised.
- **`fetch_upstream.sh`** on the existing scratch: added the missing upstream `LICENSE`, removed 2 `__pycache__`
  directories, extract "already equals" 9c0c17c; no new `__pycache__` after the dry run's upstream job (`-B`).
- **Hash locks:** `uv pip install --dry-run --require-hashes` of each lock into an empty Python 3.13 venv resolves
  (25 / 132 / 120 packages). `lab/setup_env.sh` and the installers were not run.
