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
| Citi Bike | −45.0% [−46.9, −43.0] | −67.9% [−71.2, −64.3] | −52.3% [−56.3, −48.1] | −44.1% [−47.8, −40.2] |
| Uber | +5.7% [+4.3, +7.1] | +16.9% [+11.8, +22.2] | −2.5% [−5.4, +0.5] | +3.5% [−1.0, +8.3] |
| Lyft | +5.8% [+3.9, +7.7] | +11.4% [+6.3, +16.7] | −3.1% [−5.1, −1.0] | +4.4% [−0.4, +9.5] |
| Yellow taxi | +1.4% [−0.1, +3.0] | −1.4% [−4.7, +2.1] | −9.2% [−12.4, −5.9] | +1.6% [−1.6, +4.8] |
| Green taxi | +2.0% [+0.3, +3.7] | +0.9% [−4.3, +6.4] | −12.9% [−16.5, −9.0] | +2.2% [−1.6, +6.1] |

**What changed:** version 1 called yellow-taxi rain effects significant (+2.1% light, −1.8% heavy); version 2 does not.
The robust findings are that bikes collapse in rain and cold, app rides rise in rain, and every street-hail mode falls in snow.
Still associations, not causal effects: rain also changes who is out and why.
