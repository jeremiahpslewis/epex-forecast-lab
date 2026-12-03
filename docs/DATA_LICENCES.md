# Data and model licences

Checked on 2026-12-02. This note records the terms of every data source and model that the lab and the app use, and
what those terms say about the lab's own published output: quarter-hourly DE-LU day-ahead price forecasts and their
daily error scores. It is a reading of the published terms, not legal advice. Where a question is open, the note says
so.

## Which sources are actually used

The sources were confirmed by searching `lab/`, `predictor/`, `install/` and `docs/` on 2026-12-02.

- **Day-ahead prices** come from `api.energy-charts.info/price` (`predictor/model/pricestore.py`). The app fetches eight
  zones for training and cross features: DE-LU, AT, BE, FR, NL, SE4, DK1 and DK2 (`lab/live/live_fetch.py`). The live
  run, the harness and the scorer (`lab/live/score_live.py`) remove the ENTSO-E key from their environment and use
  Energy-Charts only.
- **ENTSO-E** (`web-api.tp.entsoe.eu`, through `entsoe-py`) is the price fallback when Energy-Charts has nothing new,
  and the source of load forecasts for zones that have `use_entsoe_load_forecast` set (not DE). It is reached only by
  the installed API service (`install/bin/run-api.sh`), and only when a key is set. Research trial I006 also used
  ENTSO-E A80 unavailability documents (`docs/TRIALS.md`).
- **Nord Pool** (`dataportal-api.nordpoolgroup.com/api/DayAheadPrices`) is a third price fallback. It is off unless
  `EPEXPREDICTOR_USE_NORDPOOL` is set, and nothing in `install/` or `lab/` sets it. Only the live integration test in
  `tests/test_pricestore.py` calls it.
- **SMARD** (Bundesnetzagentur) is not called by any code. It matters anyway, because Energy-Charts names
  "Bundesnetzagentur | SMARD.de" as the licensor of the DE-LU price series it serves. Trial I006 also used SMARD's
  power-plant list from scratch (`docs/results/I/PIVOTAL.md`).
- **TSO day-ahead wind, solar and load forecasts** come from `api.energy-charts.info/public_power_forecast`
  (`predictor/model/residualload.py`).
- **Gas prices** come from the Trading Hub Europe (THE) data export, `api.tradinghub.eu/api/dataexport/xmlexport`
  (`predictor/model/gaspricestore.py`). The fields read include `VTPDailyAveragePrice` and `GasdayIndexPriceEEX*`.
  The second is an EEX gas-day index that THE republishes.
- **Bundesnetzagentur "THE Future (M+1)" page.** This is not in the original task list. Upstream's own gas store reads
  it. `lab/upstream/upstream_bt.py` replays a copy saved in scratch (`page_20261201.html`) for one upstream variant;
  the headline upstream run uses THE instead (`docs/UPSTREAM.md`).
- **Weather (Open-Meteo API).** The lab and app call `api.open-meteo.com`, `historical-forecast-api.open-meteo.com` and
  `previous-runs-api.open-meteo.com` (`predictor/model/weatherstore.py`, `lab/live/live_fetch.py`, `lab/inputs/`). The
  requests set no `models=`, so Open-Meteo's best-match blend is used. Its model runs are logged for DWD ICON
  (D2/EU/global), ECMWF IFS 0.25, NCEP GFS, Météo-France AROME, and KNMI and DMI HARMONIE.
- **Weather (Open-Meteo S3).** The lab reads the public open-data bucket `s3://openmeteo` (`lab/inputs/s3_weather.py`)
  for ECMWF IFS 0.25 vintages (`ifs_live.py`, `ifs_build.py`). Derived series are stored in the data repository under
  `inputs/ifs/`.
- **DWD MOSMIX** station forecasts come through Bright Sky, `api.brightsky.dev` (`lab/inputs/mosmix_log.py`). They are
  logged in the data repository under `inputs/mosmix/`.
- **Timestral** is used for both code and weights. The code is `github.com/mistralai/timestral` at `a534bdb`
  (`requirements-timestral.txt`). The weights are `mistralai/Timestral-123M` at revision `5a14728`
  (`predictor/model/timestralblend.py`).
- **Upstream code** is b3nn0/EpexPredictor at `9c0c17c`, in `predictor/` and fetched by `lab/upstream/fetch_upstream.sh`.

EPEX SPOT is never contacted directly. It runs the auction that produces the DE-LU day-ahead prices, so its conditions
are the starting point for any question about those prices.

## Summary

"Private research" means fetching and using the data in scratch to train and score. "Publishing" means publishing our
own forecasts and daily MAE scores, never the prices themselves.

| source | what we use | licence / terms | private research OK? | publishing our forecasts / scores OK? | commercial use OK? | required attribution |
|---|---|---|---|---|---|---|
| EPEX SPOT (originator of DE-LU prices) | none directly; the auction results reach us through Energy-Charts (SMARD) | EPEX SPOT General Conditions of Data Use (1 Nov 2025). These bind contracting parties, i.e. buyers of EPEX data products. We have no contract. | Not addressed for non-licensees. A licensee would need consent for ML training (see below). | Derived data that does not display the prices and from which they "cannot be readily extracted" is outside "Information Product". This is a judgement call, see below. | Needs an EPEX licence for any use of the prices themselves | "Source: EPEX SPOT SE" when Information Product is distributed. We do not distribute it. |
| Energy-Charts (Fraunhofer ISE) | `/price` for 8 zones; `/public_power_forecast` | API: "Unless stated otherwise … CC BY 4.0". `/price`: DE-LU, AT, BE, DK1, DK2, FR, NL, SE4 and others are "licensed as CC BY 4.0 from Bundesnetzagentur \| SMARD.de". All other zones are private and internal use only. Rate limit: `/price` 2 per minute. | Yes | Yes, for all 8 zones we use, under CC BY 4.0 with attribution | Yes under CC BY 4.0 for those zones. Higher limits ("commercial access") need contact with Fraunhofer ISE. | "Energy-Charts.info" (API data); for prices also "Bundesnetzagentur \| SMARD.de", CC BY 4.0 |
| SMARD (Bundesnetzagentur) | indirectly, as licensor of the Energy-Charts price series; plant list in trial I006 | CC BY 4.0 for market data. The page adds that the licensing of wholesale prices is under review in the HEDWIG procedure. | Yes | Yes for SMARD data. For the price series it is only as settled as SMARD's review allows. | CC BY 4.0 places no restriction. Wholesale-price licensing is open (HEDWIG). | "Bundesnetzagentur \| SMARD.de" |
| ENTSO-E Transparency Platform | price fallback and non-DE load forecast, API service only, only when a key is set; A80 in trial I006 | Terms of Use (29 Mar 2023). The CC BY 4.0 "free re-use" list (18 Oct 2023) includes day-ahead load forecasts (art. 6.1.b) but **not day-ahead prices (art. 12.1.d)** and not unavailability data (art. 15.1). | Yes (registered data user with a security token) | Load forecast: yes (CC BY). Prices: unlisted data need the primary owner's agreement before re-use, so do not publish anything sourced from the ENTSO-E price path. | Load forecast: yes (CC BY). Prices: no, without the owner's agreement. | Name the "ENTSO-E Transparency Platform" as source; no implied endorsement |
| Nord Pool | code path, disabled by default; live test only | Data Services General Terms v10 (Jul 2023): the internal-use licence forbids website publication and redistribution, which need a paid redistribution licence. Terms for the free public data portal: **unverified**, because the website terms page could not be retrieved. | Unverified (free portal) | Do not enable for published runs | No, without a licence | n/a |
| THE (Trading Hub Europe) | gas VTP daily price and EEX gas-day index, XML export | Manual: no authentication; "published market data, open to everyone"; fair-use limits; a User-Agent naming the application is mandatory. **Licence: unverified.** The manual states none, and no data-use terms page was found. The `GasdayIndexPriceEEX*` fields are EEX prices. | Yes (open access, fair use) | Likely yes: only our forecasts, not gas prices, are published. Unverified. | Unverified | none stated; credit "Trading Hub Europe" as good practice |
| Bundesnetzagentur "THE Future (M+1)" page | saved copy, one upstream variant only | **Unverified.** BNetzA's website terms were not checked, and the figures are EEX futures prices. | Yes (in scratch only) | Nothing from it is published | Unverified | n/a |
| Open-Meteo API | forecast, historical-forecast and previous-runs APIs, best-match models | Free API: "only … for non-commercial purposes", "Less than 10'000 API calls per day, 5'000 per hour and 600 per minute". Data under CC BY 4.0. Upstream models: DWD and ECMWF CC BY; NOAA, Météo-France and others under their own terms (linked from the Open-Meteo licence page). | Yes (non-commercial, within the limits) | Yes (CC BY 4.0) | **No on the free tier.** A paid plan is needed for commercial use. | "Weather data by Open-Meteo.com" with a link, next to where data are shown |
| Open-Meteo open data on AWS S3 | ECMWF IFS 0.25 `.om` files; derived point series in the data repo | Bucket licence CC BY 4.0 (open-data README; AWS Open Data Registry). The data are ECMWF's, so ECMWF's terms also apply. | Yes | Yes | Yes (CC BY 4.0; no free-tier restriction on the bucket) | Open-Meteo plus the ECMWF wording below |
| ECMWF open data (IFS) | IFS 0.25 forecasts through Open-Meteo (API and S3) | CC BY 4.0 plus the ECMWF Terms of Use: "may be redistributed and used commercially, subject to appropriate attribution" | Yes | Yes | Yes | ECMWF wording, see Required actions |
| DWD open data (MOSMIX) | station forecasts via Bright Sky, logged in the data repo | dwd.de legal notice: geodata and high-value datasets may be re-used under CC BY 4.0 with a source note. The page no longer mentions GeoNutzV. | Yes | Yes | Yes | "Quelle: Deutscher Wetterdienst" (extracts and format changes). For edited data, at least "Datenbasis: Deutscher Wetterdienst, …" with a note of the change. |
| Bright Sky | relay of DWD MOSMIX | "Bright Sky is free-to-use for all purposes … the DWD's Terms of Use apply to all data you retrieve through the API." Code: MIT. | Yes | Yes (DWD terms) | Yes | DWD source note; crediting Bright Sky is courtesy |
| Timestral weights `mistralai/Timestral-123M` | pretrained model at revision `5a14728` | "Modified MIT License". The attribution notice must be kept, and no rights apply if the user's company or employer has monthly revenue over USD 20 million. | Yes | Yes (forecasts are output, not copies of the model) | Yes, below the revenue threshold. Above it, a commercial licence from Mistral AI is required. | Keep "Attribution notice: 2026 - Mistral AI" if the weights are redistributed (we do not) |
| Timestral code | `mistralai/timestral` at `a534bdb` | Apache License 2.0 (`LICENSE` at that commit) | Yes | Yes | Yes | Apache-2.0 notices if redistributed (not vendored) |
| JAO publication tool (Core flow-based) | maximum net positions (`maxNetPos`) and net positions (`netPos`) per hour, lab backtests only (`lab/market/jao_mnp.py`); earlier bulk domains in scratch | **Unverified.** The publication tool states no licence on its pages, and JAO's website terms were not checked. Access is open (no key). | Yes (open access; data kept in scratch) | Aggregates only in the repos (distributions, shares of hours); no hourly series | Unverified | none stated; credit "JAO (Joint Allocation Office), Core publication tool" as good practice |
| b3nn0/EpexPredictor | `predictor/`, `tests/`; upstream at `9c0c17c` | BSD 3-Clause, Copyright (c) 2025 Adrian Batzill. Confirmed at `9c0c17c` and on `main`, and already in `LICENSE` and `NOTICE.md`. | Yes | Yes | Yes | Already done in `LICENSE` and `NOTICE.md` |

## The key question: publishing forecasts and scores derived from EPEX prices

Neither repository stores or publishes EPEX prices. The prices are used in scratch to train the models and to compute
daily MAE scores. What we publish is a forecast issued before the auction, and one MAE number per day and member.

**What the terms say.** The DE-LU series we fetch is labelled by Energy-Charts as CC BY 4.0 from "Bundesnetzagentur |
SMARD.de", published unchanged. CC BY 4.0 allows sharing and adapting, commercial use included, with attribution. On
that label alone, both the forecasts and the scores are permitted. EPEX's General Conditions bind only parties that
buy EPEX data, and we have no contract with EPEX. Even within those conditions, "Derived Information Product" means data
"which does not display the Information Product and from which the underlying Information Product cannot be readily
extracted", and it "shall not be considered Information Product". Property rights in such derived data "rest with the
creator". A forecast made before the auction does not display the result. A daily MAE cannot be inverted back into 96
quarter-hour prices.

**What remains a judgement call.**

- **The CC BY label may not be final.** SMARD's own licence page says it is "reviewing legal questions on the licensing of
  wholesale prices comprehensively" in the HEDWIG procedure ("Wir überprüfen rechtliche Fragen zur Lizenzierung der
  Großhandelspreise derzeit umfassend im Rahmen des aktuellen Festlegungsverfahrens HEDWIG"). If that review narrows the
  licence, the CC BY 4.0 label on the price series could change. This note should be re-checked when HEDWIG concludes.
- **EPEX decides what counts as derived.** Its definition keeps derived data inside "Information Product" if the prices
  "can be determined through calculation" from it, or if it "can be used instead of" them as a substitute. "In case of
  doubt, EPEX SPOT determines at its sole discretion" which side of the line a dataset falls on. Our forecasts are made
  before the auction and do not substitute for it. Per-slot errors, however, combined with the published forecast,
  would reproduce the prices exactly.
- **The `naive` score is a pure function of prices.** It is the MAE of last week's prices against this week's. As a single
  number per day it does not reveal the series. It is still the one published figure that involves no forecast of ours.
- **The ML-training clause.** EPEX's conditions say a contracting party "shall not use … the Information Products … for
  training, development, fine-tuning, validation or enhancement of any artificial intelligence ('AI') system, machine
  learning model" without written consent. The lab trains on prices. It does so as a CC BY licensee of SMARD data, not
  as an EPEX contracting party, so the clause does not bind it on its face. Whether EPEX could assert rights through
  SMARD's republication is the question that HEDWIG is meant to settle.
- **The installed API service serves forecasts only** (changed 2026-12-02). Upstream's `/prices` and `/prices_short`
  filled elapsed slots with actual prices and `/eval_plot` drew actual against predicted, while `install/bin/run-api.sh`
  binds to `0.0.0.0:8000`. The API now returns only slots after the last known price, refuses evaluation mode and
  disables `/eval_plot`. Setting `EPEXPREDICTOR_SERVE_ACTUALS=1` restores upstream's behaviour; that is for private use
  only, since for any price from the ENTSO-E fallback it would be re-use of data not on ENTSO-E's free list.

## Required actions

Attribution to add wherever forecasts, scores or derived data are published (lab `docs/live/`, the data repository's
README, any public page or API description):

- "Day-ahead prices used for training and scoring: Bundesnetzagentur | SMARD.de, via Energy-Charts.info (Fraunhofer
  ISE), CC BY 4.0. Prices are not redistributed; only our forecasts and error aggregates are published."
- "TSO day-ahead wind, solar and load forecasts: Energy-Charts.info, CC BY 4.0."
- "Weather data by Open-Meteo.com" (link to open-meteo.com), CC BY 4.0.
- ECMWF, for the IFS-derived features. Copyright: "This service is based on data and products of the European Centre
  for Medium-Range Weather Forecasts (ECMWF)". Source: www.ecmwf.int. Licence: CC BY 4.0. Disclaimer: "ECMWF does not
  accept any liability whatsoever for any error or omission in the data, their availability, or for any loss or damage
  arising from their use". Modifications: point values at 58 DE grid points, resampled and re-indexed by vintage.
- DWD MOSMIX log: "Quelle: Deutscher Wetterdienst (MOSMIX), via Bright Sky", CC BY 4.0. If units or values are
  converted, use "Datenbasis: Deutscher Wetterdienst" with a short note of the change.
- Gas: "Gas prices: Trading Hub Europe data export (includes EEX gas-day index)". This is not required by any published
  term, but it is good practice while the licence is unverified.

Things not to do:

- Do not commit any realised or actual price series, for any zone or resolution, to either repository. Keep the
  existing `export_data.py` checks.
- Do not publish per-slot (quarter-hour) errors, residuals or "actual" columns next to forecasts. Together they
  reproduce the prices. Publish only daily aggregates such as MAE and rMAE.
- Do not paste EPEX rules, conditions or other EPEX documents into either repository.
- Do not set `EPEXPREDICTOR_SERVE_ACTUALS=1` on an API instance that others can reach. The API's description now
  credits SMARD / Energy-Charts and Open-Meteo and no longer claims that ENTSO-E prices are CC BY.
- Do not enable `EPEXPREDICTOR_USE_NORDPOOL` for anything published without a Nord Pool licence.
- Do not use Energy-Charts `/price` for zones outside its CC BY list. Those zones are "for private and internal use only",
  in raw or derived form. All eight zones in use today are on the list. Check again before adding a zone.

Commercial-tier triggers:

- **Open-Meteo.** The free API is non-commercial only. Any subscription, advertising, paid product or undisclosed
  commercial research that uses the API requires a paid plan. So does going above 10,000 calls per day, 5,000 per hour
  or 600 per minute. The bulk downloaders (`lab/inputs/dl_dense*.py`, `download_prev_all.py`, `fetch_*.py`) are the
  scripts most likely to hit the limits. The S3 bucket has no such tier.
- **Timestral.** If the lab is run by or for a company whose group revenue exceeds USD 20 million in a month, the weights
  licence grants no rights, and a commercial licence from Mistral AI is needed.
- **Energy-Charts.** Higher rate limits ("commercial access") need contact with Fraunhofer ISE. The app's 31 s spacing
  keeps it under the limit of 2 per minute.
- **THE.** Done 2026-12-02: the app and the lab send `epex-forecast-lab/1.0 (...)` instead of upstream's User-Agent.
  `EPEXPREDICTOR_USER_AGENT` overrides it, for example to add a contact address on a deployment.

Open items: verify the THE data-use terms, the Nord Pool public data-portal terms and the Bundesnetzagentur website terms
for the gas page, and re-check SMARD once HEDWIG is decided.

## Sources

All pages were read on 2026-12-02.

- EPEX SPOT General Conditions of Data Use, 1 November 2025:
  https://www.epexspot.com/sites/default/files/download_center_files/EPEX%20SPOT%20GENERAL%20CONDITIONS_Market%20Data%20as%20of%201st%20November%202025.pdf
  (definitions of "Derived Information Product" and "Information Product"; section 3.1 AI/ML clause; 3.3.4; 3.4).
  The epexspot.com HTML pages returned HTTP 403 to automated fetches.
- Energy-Charts API description and data licence: https://api.energy-charts.info/ (OpenAPI at
  https://api.energy-charts.info/openapi.json; sections "Rate Limiting" and "Data License"; `/price` description).
  The live `/price?bzn=DE-LU` response returns `license_info` "CC BY 4.0 (creativecommons.org/licenses/by/4.0) from
  Bundesnetzagentur | SMARD.de". Publishing notes: https://energy-charts.info/publishing-notes.html (not reachable from
  this session).
- SMARD data use: https://www.smard.de/home/datennutzung
- ENTSO-E Transparency Platform legal terms (page updated 2026-11-22):
  https://transparencyplatform.zendesk.com/hc/en-us/articles/40921911218961-Legal-Terms-and-Conditions. Terms of Use
  29 Mar 2023 (sections 2.5, 3.1, 3.3, 5.5): https://transparencyplatform.zendesk.com/hc/article_attachments/40921869376401.
  List of data available for free re-use, 18 Oct 2023:
  https://transparencyplatform.zendesk.com/hc/article_attachments/40921869379729
- Nord Pool General Terms for Data Services v10 (July 2023):
  https://www.nordpoolgroup.com/498e4c/globalassets/download-center/power-data-services/general-terms-data-services-data.pdf.
  Website terms: https://www.nordpoolgroup.com/en/about-us/terms-and-conditions-for-use/ (terms text not retrievable).
- THE DataExport API manual: https://api.tradinghub.eu/api/dataexport/manual/en (sections 2, 3.2, 5)
- Open-Meteo terms: https://open-meteo.com/en/terms. Licence: https://open-meteo.com/en/licence (per-provider table read
  through a summarising fetch, not verbatim). Open data README: https://github.com/open-meteo/open-data (section
  "License"). AWS registry: https://registry.opendata.aws/open-meteo/
- ECMWF open data: https://www.ecmwf.int/en/forecasts/datasets/open-data. Licence and attribution wording:
  https://apps.ecmwf.int/datasets/licences/general/
- DWD legal notice: https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise_node.html. Source-note rules:
  https://www.dwd.de/DE/service/rechtliche_hinweise/vorlagen_quellenangabe.html
- Bright Sky: https://brightsky.dev/ (section "Terms"). Code licence: https://github.com/jdemaeyer/brightsky (MIT)
- Timestral weights: https://huggingface.co/mistralai/Timestral-123M (LICENSE at revision
  `5a147287addda85f6acd8da3fb8858fe9af7e8f7`). Code: https://github.com/mistralai/timestral (LICENSE at
  `a534bdbd244d64f3d9d743f46c7bf6fc330ed4ff`).
- EpexPredictor: https://github.com/b3nn0/EpexPredictor (LICENSE at `9c0c17c6eb6af297b1ba933af930c0acf3689ff9`)
