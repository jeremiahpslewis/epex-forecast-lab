# CF-REVISIONS-001 (DRAFT, not frozen): `ifsrl` shadow, the champion with residual-load boosters trained on IFS weather

Status: **draft for the owner's decision (tier 2)**, 2026-12-23. This is not a frozen spec. It is markdown rather than
`schema.json`, because that schema describes LAD level corrections and this is a shadow member. The code commit and the
first forward day are filled in at freeze. Evidence: `docs/research/cf/REVISIONS.md` §2, §4, §4b and §5 option (b).

## Purpose and decision

Since about 2026-12-02 the live grid weather has been ECMWF IFS 0.25 only. The champion's residual-load boosters are
trained on an ICON-first archive. `ifsrl` removes that mismatch by training and serving the boosters on the same model.
The forward record decides whether `ifsrl` should replace the champion's RL component, which would be a later tier-2
promotion under DESIGN §4. It is not expected to remove the December level error (REVISIONS §4b puts the weather
source at about 0.3 ct/kWh of the blend level and finds no MAE effect).

## Specification

- **Member:** the frozen champion (37978d1 code, `rl` base, midnight gate). Every price model, Timestral, the market
  route and the blend are unchanged. **Only the DE grid weather store that trains the RL boosters is different.**
- **Grid store (training):** `gridweather_v1_DE_LU`, built from the S3 rolling series `data/ecmwf_ifs025`. This is
  `s3_weather.py store --store GRID --mode rolling --models ecmwf_ifs025`, which uses the same code path as today's
  IFS fallback: 120 m wind from 100 m by the 1/7 power law, and shortwave as stored.
  - The store covers 2025-03-01 to the newest settled day. S3 holds this series from 2024-01.
  - It is kept as a separate store directory (`$LAB_SP/ifsrl/stores`) and never mixed into the champion's store.
  - It is extended each night with the same rolling read the live fetch already makes.
- **Serving (forecast window):** today's live grid weather, which is IFS-only and read from S3 rolling at the fetch.
  Nothing changes there.
- **Zone weather stores:** unchanged, the champion's. The grid-only arm of REVISIONS §4 carried 93 % of the effect.
- **Boosters:** as `predictor/model/residualload.py`.
  - LightGBM params `{learning_rate 0.05, num_leaves 31, force_col_wise}`, 400 rounds.
  - Targets: TSO day-ahead load, wind and solar.
  - Retrained every night on `[cutoff − 540 d, cutoff]`, as the champion.
- **Gate:** the same as the champion. IFS runs count only if their S3 `created_at` falls before the fetch. TSO, price
  and gas cut at D-1 23:45. No new input.
- **Shadow name:** `ifsrl`. Forecast columns `ifsrl_trees`, `ifsrl_timestral`, `ifsrl_market`, `ifsrl_blend`, plus
  `ifsrl_rl_*_GW`, added to `forecast_<D>_all.csv` the way `matched` is. Implementing it is DAILY's work, in `lab/live`
  after the owner's approval.
- **Compute:** one extra champion-size run, about 4–6 min per night in parallel with the others. DAILY has to confirm
  this against the 25-minute window.

## Scoring (pre-registered at freeze)

- **Compared against:** the champion of the same night (same snapshot and gate). As secondary references, `matched`
  and `matchedifs`.
- **Primary:** the daily difference in blend MAE, `ifsrl.blend − champion.blend`, in ct/kWh.
  - Report the mean with a 7-day block-bootstrap interval.
  - Decision rule: DESIGN §4's sequential test, with no promotion before 28 scored days.
- **Secondary:**
  - RL MAE and bias against the TSO day-ahead figures, overall and for wind;
  - the daily level error alpha_d, median over QH;
  - the five local windows.
- **First forward day:** the first D whose gate falls after both the freeze commit on main and the shadow's first
  successful dry run. That is no earlier than 7 days after the owner's yes, to leave time for implementation and the
  dry run.
- **Backtest before the freeze** (labelled backtest; the harness at the midnight gate): the 11 A/B days of REVISIONS §4
  and §4b, 11-17 to 11-23 and 12-12, 12-14, 12-18 and 12-21. Run with the IFS-trained store against the champion and
  report blend MAE and RL errors. This is a screen only. It must not tune anything.
- **Abandon if:** after 28 days the blend MAE difference has an upper 90 % bound above +0.10 ct/kWh and the RL MAE is no
  better. If DWD ICON comes back on the regular-grid S3 datasets, re-evaluate.

## Known risks

- IFS 3-hourly steps weaken the solar features (ICON_IFS.md).
- The power-law 120 m wind is an approximation.
- Training is still on short-lead history while the forecast for D uses 2-day-old runs. That is the same structure as
  the champion's now.
