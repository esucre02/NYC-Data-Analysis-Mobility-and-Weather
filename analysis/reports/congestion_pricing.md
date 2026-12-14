# Did congestion pricing change how people move in Manhattan?

NYC started charging vehicles to enter Manhattan south of 60th Street (the Congestion Relief Zone, CRZ) on 5 January 2025.
TLC trips pay a per-trip surcharge ($0.75 taxi, $1.50 app ride). This study uses the project's TLC and Citi Bike data,
Jan 2022 to Oct 2026. Code: [`analysis/congestion_pricing.py`](../congestion_pricing.py). Outputs: `analysis/output/congestion_pricing/`.

## Design
- **Treated:** 38–39 taxi zones south of 60th St. **Primary control:** 19–21 Manhattan zones north of a buffer above 60th St.
  Zones that straddle the boundary (Lincoln Square, Lenox Hill, UES South), Central Park, Roosevelt Island and the airports are dropped.
- **Pickups:** Poisson pseudo-maximum likelihood (PPML) on zone × month counts with zone and month fixed effects; SEs clustered by zone.
- **Speed:** door-to-door taxi and app-ride speed on routes with both ends inside the same area (1,403 CRZ routes, 403 control routes);
  log speed on route and month fixed effects, weighted by trips, SEs clustered by route.
- **Checks:** event studies by quarter (pre-trends), a 2023–2025 window, area-specific seasonality, area-specific linear trends,
  and a second control group (Brooklyn, Queens, Bronx).

## Results (vs Upper Manhattan, 95% intervals)

| Outcome | 2023–2025 | + area seasonality | 2022–2026 + area trend | Verdict |
|---|---|---|---|---|
| Citi Bike trips starting in the zone | **+9.8%** [+6.7, +13.0] | +9.9% [+6.8, +13.2] | +8.2% [+4.9, +11.7] | Robust: about +8 to +10% |
| App-ride (Uber + Lyft) pickups | −4.5% [−6.8, −2.1] | −4.5% [−6.8, −2.0] | −0.5% [−2.1, +1.0] | Fragile: small drop, or none once the pre-existing trend is allowed for |
| Yellow taxi pickups | −3.0% [−10.5, +5.2] | −3.0% [−10.6, +5.2] | −7.4% [−15.1, +1.0] | No clear effect |
| Taxi and app-ride speed in the zone | +1.8% [+1.4, +2.2] | +1.8% [+1.5, +2.2] | +7.1% to +10.7% | Faster, size depends on assumptions; gain faded in 2026 |

Average speed inside the zone (mph): 2022 9.00, 2023 8.49, 2024 8.24, **2025 8.32**, 2026 7.99. Upper Manhattan: 11.41, 11.34, 11.27, 11.08, 10.93.
Inside the zone, the long slowdown paused in 2025 (+1.0% vs 2024, while the control slowed 1.7%), then resumed in 2026.

## What I'd say, and what I wouldn't
- **Defensible:** congestion pricing coincided with a clear relative rise in Citi Bike use inside the zone (about +9%), consistent across
  specifications with flat pre-trends, and a modest, temporary improvement in trip speeds in 2025.
- **Not defensible:** a large drop in taxi or app-ride demand. The app-ride estimate disappears once the zone's pre-2025 relative decline
  is modelled, and yellow taxis show no significant change.
- **The outer-borough control fails** the pre-trend check: yellow taxi and Citi Bike activity there grew rapidly before 2025 (Citi Bike
  expanded, apps began dispatching yellow cabs), so those estimates are reported in the CSV but not used.
- **Limits:** door-to-door trip speed includes pickup and drop-off behaviour on local streets, not traffic speed on corridors; Upper
  Manhattan may itself be affected (spillover), which would bias effects toward zero; the 2026 data ends in October.

Rerun on the cleaned (v2) data: the Citi Bike, app-ride and speed estimates are unchanged to one decimal; the yellow-taxi estimate moved from −4.0% to −3.0% and stays insignificant.
