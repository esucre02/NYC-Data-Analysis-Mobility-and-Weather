# Weather elasticity: checking the model, not just fitting it

Code: [`analysis/elasticity_v2.py`](../elasticity_v2.py). Outputs: `analysis/output/elasticity_v2_*.csv`, `analysis/output/history_effects.csv`.

## What was wrong with version 1
Version 1 fitted a Poisson regression per mode and year (hour × daytype and ISO-week fixed effects), clustered errors by day,
and pooled years with a fixed-effect inverse-variance mean. Diagnostics on its residuals:

| Mode | Pearson dispersion (Poisson assumes 1) | Residual autocorrelation, lag 1 h | lag 24 h |
|---|---:|---:|---:|
| Uber | 420 | 0.83 | 0.29 |
| Yellow taxi | 265 | 0.85 | 0.26 |
| Lyft | 181 | 0.84 | 0.34 |
| Citi Bike | 113 | 0.69 | 0.21 |
| Green taxi | 12 | 0.79 | 0.26 |

Counts are hugely overdispersed and errors persist across hours and days (weather comes in multi-day spells), and the effects
differ by year, so a fixed-effect pooled mean overstates precision.

## Version 2
- Negative binomial (NB2) per mode and year; alpha from the Cameron–Trivedi auxiliary regression. NB has lower AIC in **every** mode-year.
- Standard errors clustered by ISO week, which covers multi-day weather spells.
- Years pooled with a DerSimonian–Laird random-effects model; between-year heterogeneity (tau, I²) is reported.

Intervals widen (median SE ×1.23 per year, more after random-effects pooling); point estimates barely move.

## Results, all years pooled (95% intervals)
| | Light rain | Heavy rain | Snowing | Below 32°F |
|---|---|---|---|---|
| Citi Bike | −45.0% [−46.9, −43.0] | −68.0% [−71.2, −64.3] | −52.3% [−56.3, −48.1] | −44.1% [−47.8, −40.2] |
| Uber | +7.2% [+5.6, +8.9] | +18.9% [+14.8, +23.2] | −1.3% [−4.4, +2.0] | +6.6% [+2.0, +11.4] |
| Lyft | +6.9% [+5.2, +8.7] | +13.3% [+8.9, +17.9] | −2.6% [−5.2, +0.0] | +5.7% [+1.8, +9.9] |
| Yellow taxi | +1.4% [−0.0, +2.9] | −1.4% [−4.7, +2.0] | −9.2% [−12.3, −5.9] | +1.5% [−1.6, +4.8] |
| Green taxi | +2.0% [+0.4, +3.7] | +0.9% [−4.3, +6.4] | −12.9% [−16.6, −9.0] | +2.2% [−1.6, +6.1] |

Fitted on the cleaned (v2) data. Uber and Lyft now include 2015 to 2018 from the base-level for-hire files
(12 and 11 years instead of 8); their rain effects grew slightly (Uber heavy rain +16.9% before, +18.9% now) and every
other figure moved by 0.1 points or less.

## Robustness: one station or three?
Central Park is one point in a 300 square mile city. [`analysis/weather_robustness.py`](../weather_robustness.py) refits the
same model with each hour classed by the median of Central Park, JFK and LaGuardia (snow when two report it).
The two agree on 96% of hours; most disagreements are hours that Central Park calls light rain and the city median calls dry.

| | Heavy rain, Central Park | Heavy rain, three stations | Light rain, Central Park | Light rain, three stations |
|---|---|---|---|---|
| Citi Bike | −68.0% [−71.2, −64.3] | −70.6% [−74.6, −65.9] | −45.0% [−46.9, −43.0] | −50.3% [−52.1, −48.5] |
| Uber | +19.0% [+14.9, +23.2] | +19.5% [+13.3, +26.1] | +7.2% [+5.6, +8.9] | +7.4% [+5.4, +9.4] |
| Lyft | +13.3% [+8.9, +17.9] | +13.5% [+7.9, +19.5] | +6.9% [+5.2, +8.7] | +7.3% [+5.4, +9.2] |
| Yellow taxi | −1.4% [−4.7, +2.0] | −2.3% [−5.7, +1.2] | +1.4% [−0.0, +2.9] | +0.2% [−1.4, +1.9] |

Every conclusion holds. The Citi Bike light-rain effect is larger with three stations (−50% vs −45%), which is what
measurement error in a single gauge predicts: misclassified dry hours dilute the estimate toward zero.

**What changed:** version 1 called yellow-taxi rain effects significant (+2.1% light, −1.8% heavy); version 2 does not.
The robust findings are that bikes collapse in rain and cold, app rides rise in rain, and every street-hail mode falls in snow.
Still associations, not causal effects: rain also changes who is out and why.
