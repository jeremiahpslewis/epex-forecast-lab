# E: does the gas-day handling explain the app's lead over the champion? (check, 2026-12-03)

**Question.** On 2026-12-04 the app's blend scored 3.76 ct/kWh against the champion's 4.42, almost all of it in the
tree member (4.67 against 6.75). One known input difference is gas: when THE has already published the gas price for
day D before the run, the app uses it and the champion cuts it (it carries D-1's price forward). Does that explain the
gap?

**Answer: no.** Removing the D gas price from the app's inputs changes its forecasts by about as much as a plain rerun
of the app on the same inputs does. What the check does show is that the app's tree member is not reproducible: two
runs on identical inputs differ by up to 0.37 ct/kWh in daily MAE.

## Protocol

- Days: the four live days on which gas day D was in the store at fetch time (11-28, 12-02, 12-03, 12-04). On 11-29
  and 12-01 it was not, so the app and the champion saw the same gas.
- For each day, two reruns of `lab/live/app_run.py` on a copy of that day's input snapshot:
  - **rerun:** inputs unchanged (measures run-to-run noise);
  - **gas removed:** THE gas rows after the cutoff (D-1 23:45 local) dropped from the DE, AT and BE gas stores, as
    the champion does.
- Scored against the published DE prices, as `score_live.py` does. MAE in ct/kWh per member and for the blend.

## Results

| day | variant | trees | Timestral | market | blend | D gas vs D-1 (EUR/MWh) |
|---|---|---|---|---|---|---|
| 2026-11-28 | app live | 0.803 | 1.032 | 0.833 | 0.816 | -2.83 |
| 2026-11-28 | app rerun | 0.745 | 1.046 | 0.812 | 0.780 |  |
| 2026-11-28 | app gas removed | 0.790 | 1.057 | 0.812 | 0.821 |  |
| 2026-11-28 | champion | 0.950 | 1.070 | 0.841 | 0.867 |  |
| 2026-12-02 | app live | 1.955 | 1.421 | 1.554 | 1.400 | -1.22 |
| 2026-12-02 | app rerun | 1.585 | 1.426 | 1.494 | 1.326 |  |
| 2026-12-02 | app gas removed | 1.618 | 1.423 | 1.494 | 1.397 |  |
| 2026-12-02 | champion | 1.590 | 1.464 | 1.518 | 1.364 |  |
| 2026-12-03 | app live | 20.957 | 17.589 | 16.700 | 18.338 | -1.38 |
| 2026-12-03 | app rerun | 20.728 | 17.536 | 16.657 | 18.237 |  |
| 2026-12-03 | app gas removed | 20.536 | 17.539 | 16.657 | 18.193 |  |
| 2026-12-03 | champion | 20.955 | 17.523 | 16.604 | 18.301 |  |
| 2026-12-04 | app live | 4.673 | 3.771 | 4.153 | 3.757 | -0.99 |
| 2026-12-04 | app rerun | 4.876 | 3.813 | 4.190 | 3.888 |  |
| 2026-12-04 | app gas removed | 5.229 | 3.755 | 4.111 | 3.784 |  |
| 2026-12-04 | champion | 6.746 | 3.792 | 4.145 | 4.415 |  |

The last column is the change of the D gas price against D-1 in the store.

**Reading:**
- **Noise:** a plain rerun moves the app's trees by 0.06–0.37 and its blend by 0.04–0.13. Timestral and the market
  route move by at most 0.06.
- **Gas:** removing D's gas price moves the blend by −0.04 to +0.07 against the rerun, within that noise. On 12-04 the
  trees move by +0.35 against a rerun noise of 0.20, which is borderline.
- **12-04:** the champion's trees (6.75) are worse than all three app runs (4.67–5.23) by far more than noise or gas.
  The cause lies in how the champion's harness trains the trees (retraining at the cutoff with its own residual-load
  path) and is not identified here.
- **Live comparisons:** with six live days and tree noise of this size, the app-versus-champion differences in the
  scoreboard are mostly training noise, except on 12-04.

## Consequences

1. Gas-day handling is not a reason to change the champion's rule.
2. The tree member's training should be made reproducible (fixed seeds, deterministic LightGBM settings) before
   live differences of a few tenths are read as anything. That change touches `predictor/` and is the owner's call.
3. Open: why the champion's trees were 2 ct worse than the app's on 12-04.
