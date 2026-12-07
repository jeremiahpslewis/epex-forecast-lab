# epex-forecast-lab

A research lab for day-ahead price forecasts for Germany. It is built around the deployed EpexPredictor ensemble.

- **Design (what the lab is meant to become):** [`docs/DESIGN.md`](docs/DESIGN.md); section 1a (proposed) describes the lab as one algorithm judged on its forward record.
- **Charter of A and the weekly meta step:** `docs/DESIGN.md` section 1b, [`docs/META_PROCEDURE.md`](docs/META_PROCEDURE.md),
  [`docs/META_LOG.md`](docs/META_LOG.md), [`docs/AGENDA.md`](docs/AGENDA.md); the policy files in `lab/policy/`.
- **Migration (what was carried over from the fork and what was left behind):** [`docs/MIGRATION.md`](docs/MIGRATION.md).
- **Daily operation (current commands):** [`docs/RUNBOOK.md`](docs/RUNBOOK.md).
- **Licence and attribution:** [`LICENSE`](LICENSE) (BSD 3-Clause, Adrian Batzill and contributors, for the app) and
  [`NOTICE.md`](NOTICE.md) (copyright of the fork's modifications, `lab/` and `docs/`).
- **Data licences** (terms of each data source and model, required attribution, what may be published):
  [`docs/DATA_LICENCES.md`](docs/DATA_LICENCES.md).
- **Data** (issued forecasts, hashes, input logs, scores, logged inputs; no prices): the separate repository
  `epex-forecast-data`.

## Layout

| path | what |
|---|---|
| `predictor/`, `tests/`, `requirements*.txt` | The app (imported from the fork at 489a6b8, see `NOTICE.md`; its docs are in `docs/APP_README.md`). `predictor/` is the app; changes reach `main` by pull request with their forward record. |
| `lab/harness/faithful_bt.py` | The as-of-gate harness. It reruns `predictor/` as it would have run at the gate (backtest), or on the morning's stores (`FAITHFUL_LIVE=1`). |
| `lab/harness/common.py` | Daily MAE and the paired 7-day block bootstrap. |
| `lab/live/` | The daily live forecast: `live_forecast.py` runs `live_fetch.py`, `app_run.py`, the harness (champion, `matched`, `matchedifs`) and upstream. It also holds the scorers `score_live.py` (live days), `score_cache.py` (stored npz) and `naive.py`, and `export_data.py` (copies a day into the data repository by allow-list). From 2026-12-07 (midnight cycle): `nightly.sh` (the whole night: prepare, issue, score, evaluate), `bootstrap_stores.py` (cold start of the price/TSO/gas stores), `weather_archive.py` (weather history kept in the data repository), `policy_run.py` (team forecast from META's policy file) and `eval_day.py` (numbers for the nightly evaluation). |
| `lab/inputs/` | Input readers, loggers and producers: `points.json` (the 58 DE grid points), `s3_weather.py` (Open-Meteo S3 bucket), `ifs_live.py` / `ifs_build.py` (ECMWF IFS vintages on the 58 grid points), `mosmix_log.py` (DWD MOSMIX), and the producers of the scratch weather archives `dl_dense.py`, `dl_dense2.py`, `download_prev_all.py`, `fetch_fresh.py`, `fetch_d1.py` (quota-limited APIs; see `docs/MIGRATION.md`). |
| `lab/policy/` | The team-forecast policy (EPEX META, `docs/DESIGN.md` 1b): `active.json`, `history/`, `schema.json`, the validator and resolver `validate.py` (the only way the nightly run reads the policy), `apply.py` (builds A from the night's members) and `topline.py` (the meta step's reader of the top-line test). |
| `lab/setup_env.sh` | Builds the three Python environments in `$LAB_SP`. |
| `install/` | Installer: a Proxmox LXC (`install/ct/`, community-scripts style) or any Debian/Ubuntu host (`install/install.sh`). |
| `lab/upstream/` | The upstream comparison: `upstream_bt.py`, `fetch_upstream.sh` (fetches b3nn0/EpexPredictor at 9c0c17c into scratch) and `faithful_bt_37978d1.py` (the pinned harness used by its backtest mode). |
| `docs/` | The record: `TEAM_PLAN.md`, `SCOREBOARD.md`, `TRIALS.md`, `LIVE.md`, `UPSTREAM.md`; per-role notes in `docs/results/`; the daily live notes in `docs/live/`. |

## Scratch (`LAB_SP`)

Everything that is not code lives in a scratch directory named by the environment variable `LAB_SP` (resolved with
`realpath`). Its default is `./scratch`, which is ignored by git, but `live_forecast.py` refuses a scratch directory
inside the checkout, so set `LAB_SP` outside it for live runs. It holds:

- the Python environments:
  - `tsvenv`: the app, LightGBM, torch and Timestral;
  - `omvenv`: `omfiles`, `s3fs` and `pyproj`, for `lab/inputs`;
  - `venv`: the app and pytest;
- the app's data stores;
- the inputs and outputs of the harness, such as `live_data/`, `faithful/`, `fresh_data/`, `dense/`, `prev_all/`,
  `prev_d1/` and `ifs_hist/`;
- the live outputs (`live/<D>/`);
- the upstream extract;
- the ENTSO-E key (`entsoe/key`). The key is never in either repository.

The fork's code used `SP` with a hard-coded default. The lab warns if `SP` is set and `LAB_SP` is not. The lab uses `LAB_SP` and passes it to every child process. The
layout inside scratch is unchanged, so an existing fork scratch directory works as it is (`docs/MIGRATION.md` names
which script produced which input).

```
export LAB_SP=/path/to/scratch
lab/setup_env.sh --weights                                            # once: tsvenv, omvenv, venv; Timestral weights into the HF cache
lab/upstream/fetch_upstream.sh                                        # once: upstream 9c0c17c -> $LAB_SP/upstream
$LAB_SP/tsvenv/bin/python lab/live/live_forecast.py --day 2026-12-04  # live forecast for D (docs/LIVE.md)
$LAB_SP/tsvenv/bin/python lab/live/live_forecast.py --day D --skip-fetch --dry-run --out DIR   # replay on a snapshot copy
$LAB_SP/tsvenv/bin/python lab/live/score_live.py --day D --part prices
$LAB_SP/tsvenv/bin/python lab/harness/faithful_bt.py --days 2026-10-14 --rl-variant base --out DIR   # always pass --out
$LAB_SP/venv/bin/python -m pytest tests
```

`faithful_bt.py` writes to `$LAB_SP/faithful/out_<vintage>` if no `--out` is given. That is where the stored champion
backtest lives, so always pass `--out`.

### Persistent state and prerequisites

- **State in a fresh cloud container (from 2026-12-07).** The price, TSO and gas history is refetched into scratch on
  every cold start (`lab/live/bootstrap_stores.py`; prices never go into either repository). The weather history that
  cannot be refetched within the nightly window (the app's weather stores, the grid d2 histories, IFS, MOSMIX) is
  restored from the data repository's `inputs/` (`lab/live/weather_archive.py restore`). `lab/live/nightly.sh` does
  both; `docs/RUNBOOK.md` has the table of what comes from where and what it costs.
- **Hugging Face cache.** The harness, `app_run.py` and the live run set `HF_HUB_OFFLINE=1`. The Timestral weights
  (`mistralai/Timestral-123M` at the revision pinned in `predictor/model/timestralblend.py`) must already be in the
  Hugging Face cache (`HF_HOME`, default `~/.cache/huggingface`) of the user that runs the lab: `lab/setup_env.sh
  --weights` fetches them once.

## Install

The installer sets up the app API. Its operational timers (forecast 09:10 UTC, MOSMIX 09:44 UTC, scoring 13:45
Europe/Berlin; `install/bin/lab-task.sh`) are **obsolete since 2026-12-07**: the lab issues at D-1 00:00 Berlin from a
Claude cloud session (`lab/live/nightly.sh`, `docs/RUNBOOK.md`), and the installer no longer enables them. It never runs
the research loop, which runs in Claude sessions. Steps (`install/setup.sh`, idempotent): Debian packages and uv; a service user `epexlab`
owning the checkout in `/opt/epex-forecast-lab` and `LAB_SP=/var/lib/epex-forecast-lab` (mode 700); the three
environments from the hash locks (`lab/setup_env.sh`); upstream 9c0c17c from github.com/b3nn0/epexpredictor; the
Timestral weights; optionally the ENTSO-E key; the API service (`uvicorn predictor.api.priceapi:app`, port 8000) and the
timers. Settings without secrets are in `/etc/epex-forecast-lab/lab.env`.

- **Proxmox LXC** (community-scripts style, Debian 13). On the Proxmox host, from a checkout of the lab:

  ```
  LAB_REPO_URL=https://github.com/<owner>/epex-forecast-lab.git GITHUB_TOKEN=<read token> bash install/ct/epex-forecast-lab.sh
  ```

  Run from a checkout, the community-scripts engine takes `install/install/epex-forecast-lab-install.sh` from it, so no
  raw download of the private repository is needed; the container then clones `LAB_REPO_URL`. Update: run the same
  script inside the container's console (`update_script`, `git pull --ff-only` as the service user).
- **Any Debian/Ubuntu host:**

  ```
  git clone <lab repository URL> && sudo epex-forecast-lab/install/install.sh        # recommended
  curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" <raw URL of install/install.sh> \
    | sudo LAB_REPO_URL=<lab repository URL> GITHUB_TOKEN="$GITHUB_TOKEN" bash      # one-liner
  ```

**Private repositories and tokens.** Cloning first and running the script from the checkout needs no token in the
scripts at all. Otherwise `GITHUB_TOKEN` (read access) is taken from the environment and handed to git for that clone
only, as an HTTP header in environment-only git configuration: it is not written to `.git/config`, to a credential
store or to any unit file, and it is not on a command line. For later `git pull`s and for pushing, set up credentials for
the service user yourself (a deploy key in `/var/lib/epex-forecast-lab/.ssh`, or a git credential helper you choose).

**Data repository and pushes.** Set `EPEX_DATA_REPO_URL` at install time (cloned into `$LAB_SP/data`), and in
`/etc/epex-forecast-lab/lab.env` set `EPEX_GIT_NAME` / `EPEX_GIT_EMAIL` (commits are skipped while they are empty) and
`EPEX_PUSH=1` once push credentials exist. Nothing is pushed until then. The installer creates no key or token.

**ENTSO-E key** (optional): `install/set-entsoe-key.sh` asks for it without echo and stores it in
`$LAB_SP/entsoe/key` (mode 600). The API gets it as a systemd credential (`LoadCredential=`), not through a unit file;
the live and scoring tasks remove it from their environment.

## Rules carried over from the fork

- Every run takes at most 20 minutes of wall-clock time.
- No EPEX price data and no EPEX rules documents go in either repository.
- The ENTSO-E key stays in scratch.
- `predictor/` is the app; changes reach `main` by pull request with their forward record, after a promotion decision
  by the user.
