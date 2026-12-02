# Notice and attribution

## The app (`predictor/`, `tests/`, `requirements*.txt`)

`predictor/` is the EpexPredictor app, by Adrian Batzill and contributors, **b3nn0/EpexPredictor**
(https://github.com/b3nn0/EpexPredictor), distributed under the BSD 3-Clause License, Copyright (c) 2025, Adrian
Batzill. The full licence text is in [`LICENSE`](LICENSE). It applies to the upstream code in `predictor/` and `tests/`
and to every part of this repository derived from it.

**Modifications to `predictor/` and `tests/` since upstream 9c0c17c:** Copyright (c) 2026 Jeremiah Lewis, under the same
BSD 3-Clause terms (the fork is a BSD fork; the conditions and disclaimer in [`LICENSE`](LICENSE) apply to them with
this copyright holder).

- **Upstream base.** The newest upstream commit contained in the fork is
  `9c0c17c6eb6af297b1ba933af930c0acf3689ff9` (9c0c17c, 2026-11-05).
  `lab/upstream/fetch_upstream.sh` fetches upstream's `predictor/` at exactly this commit into scratch, for the upstream
  comparison forecast. It is fetched, not vendored; upstream's own `LICENSE` is placed next to it.
- **Source of these files.** The files were taken as a plain copy, without history, from the fork
  **jeremiahpslewis/EpexPredictor** (deleted 2026-12-02), branch `claude/eager-fermat-vyfgf0`, commit
  `489a6b830f2f21c0d593a10b2da67a35bd799a58` (489a6b8). `predictor/` here is now the app itself; changes reach `main`
  by pull request with their forward record.
- **What the fork added on top of upstream, among other changes:**
  - the residual-load forecast for Germany;
  - Timestral as a second forecaster;
  - the market route (a model of the German auction) as a third forecaster;
  - the equal-thirds blend;
  - the forecast log, scoring and backtest metrics;
  - THE gas prices, Europe-wide and North Sea weather features, and training on 540 days.

  `docs/APP_README.md` describes these.

`predictor/` and `tests/` were byte-identical to the fork at 489a6b8 at import. Changes since then are listed in
`docs/MIGRATION.md`. No attribution in them was changed.

## Timestral (dependency, not vendored)

The app can use **Timestral**, a pretrained time-series model by Mistral AI. This repository does not contain Timestral
itself.

- **Code.** https://github.com/mistralai/timestral, pinned in `requirements-timestral.txt` at commit
  `a534bdbd244d64f3d9d743f46c7bf6fc330ed4ff`, as in the fork. It is licensed under the Apache License 2.0. This is taken
  from the `LICENSE` file and README of that repository at that commit, and from the installed package's metadata
  (`License-Expression: Apache-2.0`).
- **Weights.** They are downloaded from the Hugging Face Hub (`mistralai/Timestral-123M`, as deployed) and are licensed
  separately. The fork's README says "The model weights have their own license, see the model page". Timestral's own
  README says the weights are released under a Modified MIT license. Check the model page before you redistribute or use
  them.

## The lab (`lab/`, `docs/`, `install/`)

**Copyright (c) 2026 Jeremiah Lewis. All rights reserved (licence not yet chosen).** This covers `lab/`, `docs/` and
`install/`, except the parts derived from the app, which keep the app's licence above.

`lab/` is the research harness and live pipeline that was built in the fork under `research/coupled-auction/io_min/`.

- **Origin.** It was copied from the fork at 489a6b8 and changed since (`docs/MIGRATION.md` lists every change).
- **Pinned harness.** `lab/upstream/faithful_bt_37978d1.py` is the fork's own harness as of commit 37978d1, kept pinned
  for the upstream comparison's backtest mode. It is not upstream code. Only its path lines were changed.
- **Licence.** The lab code builds on, and imports, the BSD-licensed app.

`docs/` holds the results record of the fork's research (plan, scoreboard, trials and notes). It was copied verbatim
from the same commit.
