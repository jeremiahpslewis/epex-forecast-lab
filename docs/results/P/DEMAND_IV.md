# P: price response of German demand, Bayesian IV (first estimates, 2026-12-03)

**Question.** How much does the quantity bought at the German day-ahead auction respond to the price? The design is in
`STRUCTURAL_AGENDA.md` section 1: raw load (not residual load), with the wind and solar forecasts as instruments for
price.

**Answer so far.** One clean estimate. At night, the gap between realised load and the TSO day-ahead load forecast
falls by **1.25 GW per 100 EUR/MWh** (90% interval 1.06–1.43). At mean night load and price this is an elasticity of
about −0.03. The extra response at scarcity prices (above twice the gas cost index) is not identified: there are too
few such hours. The other two outcomes and the daytime instruments fail the exclusion restriction, each for a reason
that points to a different block of the structural model.

Scripts: `lab/demand/elasticity_iv.py` (Bayesian model, recovery check, fits) and `lab/demand/diag_2sls.py`
(classical 2SLS diagnostics). Data in scratch only (Energy-Charts load, pumping and trade; TSO forecasts from the
generation store; prices).

## Model

- **Frame:** hourly, 2025-06-01 to 2026-12-02, 13,186 hours.
- **Endogenous:** x1 = price / 100 EUR/MWh; x2 = max(0, price − 2·L) / 100, the extra slope above twice the gas cost
  index L. The knee is fixed in advance.
- **Instruments:** TSO day-ahead wind and solar forecasts, wind², wind·solar, hinges of forecast residual load at 50
  and 58 GW.
- **Controls:** TSO load forecast and its square, L, hour, weekend, month; day effects in both equations.
- **Bayesian form:** triangular (control function), fitted with NUTS in numpyro:
  - first stage x = zΠ + wG + a_day + v, with normal errors;
  - outcome y = β·x + δ·v + w·g + a_day + u, with Student-t errors;
  - priors N(0, 2) on slopes, half-normal on scales, non-centred day effects.

**Recovery check (simulated outcome with known β on the real design, every 4th hour).**

| run | change | β1 (true −0.8) | β2 (true −2.5) |
|---|---|---|---|
| 1 | simulated error built from the pooled first-stage residual | −0.15 | −0.63 |
| 2 | within-day residual (the model identifies β within days) | −0.12 | −0.43 |
| 3 | normal first stage instead of Student-t | **−0.80 [−0.93, −0.68]** | **−2.22 [−2.75, −1.69]** |

OLS on the simulated data gives −0.28 and −1.44. In runs 1 and 2:
- **Run 1:** the simulation's own instruments were invalid within days.
- **Run 2:** a Student-t first stage treats the few above-knee hours of x2 as outliers. Its v is then x2 itself, and
  β2 is not identified.

The IV argument rests on least-squares moment conditions, so the first stage keeps normal errors.

## Results

**2SLS diagnostics** (day fixed effects, day-clustered standard errors; slope β1 below the knee in GW per 100
EUR/MWh; first-stage F above 500 in every row):

| outcome | all instruments | without solar instruments | night (20–06), wind + hinges | night, wind only |
|---|---|---|---|---|
| realised − forecast load | +1.42 (0.14) | −1.90 (0.33) | −1.42 (0.32) | −1.40 (0.36) |
| net exports | −12.0 (0.3) | −17.8 (0.9) | −18.2 (1.1) | −16.3 (1.2) |
| pumped-storage consumption | −3.63 (0.10) | −2.80 (0.20) | −3.36 (0.28) | −3.50 (0.28) |

**Bayesian fits** (90% intervals):

| outcome | hours, instruments | β1 | β1 + β2 (above the knee) |
|---|---|---|---|
| realised − forecast load | night, wind and wind² (5,495 hours) | **−1.25 [−1.43, −1.06]** | −1.04 [−2.56, +0.53] |
| realised − forecast load | all, all instruments (every 4th hour) | +1.32 [+1.09, +1.53] | −1.45 |
| pumped storage | all, all instruments (every 4th hour) | −2.11 [−2.27, −1.93] | +2.66 |
| net exports | all, all instruments (every 4th hour) | −13.3 [−13.8, −12.8] | −4.4 |

R-hat ≤ 1.02 and effective sample sizes ≥ 180 in all fits.

## Reading

- **Load, daytime: solar is not a valid instrument.** With the solar instruments the slope has the wrong sign. Rooftop
  PV reduces measured load directly, and the TSO load forecast does not fully anticipate it, so solar moves the
  outcome other than through price. Without solar, and at night where it is absent, the slope is negative and stable
  at −1.25 to −1.9.
- **Load, night: the usable estimate.** About −1.25 GW per 100 EUR/MWh within a day, conditional on the TSO forecast.
  This is the response beyond what the TSO anticipates, which is the part a price forecast needs.
  - Moving the price from 100 to 300 EUR/MWh lowers demand by about 2.5 GW.
  - That is small next to the ±5 GW level error of the market route (`RECAL_CURVES.md`). Demand response alone does
    not explain the 2026-12-03 spike.
- **Exports: not a demand response.** German wind pushes exports out directly, as surplus at zero cost, and the
  neighbours' wind moves with Germany's. The slopes are large and depend on the instrument set. Exports belong in the
  import block of the coupled market, with neighbours' residual loads and the flow-based capacities (agenda section 2).
- **Pumping: a storage decision, not a static one.** The slope below the knee is negative and stable, and the slope
  above it is positive and large. Pumps trade the spread across hours, which wind and solar shape directly, not the
  price of the hour. This is the storage block of agenda section 2a. The test proposed there (pumping against the
  next day's expected peak, conditional on the hour's price) comes next.

## Storage test: does night pumping follow the day's peak? (`lab/demand/storage_spread.py`)

The auction clears all hours of a delivery day together, so night pump bids already know that day's peak.

- **Sample:** night hours 00:00–06:00 local, 3,299 hours on 550 days.
- **Regression:** 2SLS of pumped-storage consumption on two prices:
  - the hour's own price;
  - the same day's peak price (maximum over 07:00–21:00).
- **Instruments:** the hour's wind forecast and its square; the day's maximum forecast residual load over 07–21 and
  its mean wind.
- **Controls:** TSO load forecast, L, hour, weekend, month. Standard errors are clustered by day.
- **First-stage F:** 2,164 for the own price and 590 for the peak.

| | own price | day's peak |
|---|---|---|
| 2SLS (GW per 100 EUR/MWh) | −3.11 (0.24) | **+0.83 (0.13)** |
| OLS | −1.99 | +0.29 |

German pumps buy more at night when the day's peak is expected to be high, at a given night price. That is the
mechanism behind the high, flat night of 2026-12-04.
- **Size of the effect:** about +0.8 GW of night pumping per 100 EUR/MWh of peak. Mean night pumping is 1.44 GW,
  mean night price 107 and mean peak 186 EUR/MWh.
- **What it leaves out:** the larger part of the effect probably sits abroad, in the Alpine and Nordic reservoirs. The
  German pumping series does not see it, and neither do batteries.
- **For the model:** a storage block with demand of the form −3.1·p_h + 0.8·p_peak (GW per 100 EUR/MWh) is a starting
  point. The neighbours' share would come in through the import block.

## Next

1. A prior for the demand block of the joint model: β1 ~ N(−1.25, 0.15²) GW per 100 EUR/MWh at night. Day hours
   need an instrument set without solar, or a load measure that includes rooftop PV.
2. Scarcity range: a literature prior, stated as such. The data identify nothing above the knee.
3. Storage block: done for German pumping at night (above); next, all hours with the day's off-peak and peak prices,
   and the neighbours' reservoirs through the import block.
4. Exports: model them in the import block, not here.
