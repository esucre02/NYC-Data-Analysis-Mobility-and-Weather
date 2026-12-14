-- ported from archive/superseded/sql/history/02_marts.sql
WITH holidays AS (
    SELECT DISTINCT d FROM (
        SELECT make_date(y, 1, 1) d FROM range(2009, {{ year_after_end() }}) t(y) UNION ALL
        SELECT make_date(y, 7, 4) FROM range(2009, {{ year_after_end() }}) t(y) UNION ALL
        SELECT make_date(y, 12, 25) FROM range(2009, {{ year_after_end() }}) t(y) UNION ALL
        SELECT make_date(y, 11, 1) + INTERVAL ((4 - isodow(make_date(y, 11, 1)) + 7) % 7 + 21) DAY FROM range(2009, {{ year_after_end() }}) t(y) UNION ALL -- Thanksgiving
        SELECT make_date(y, 5, 31) - INTERVAL ((isodow(make_date(y, 5, 31)) - 1) % 7) DAY FROM range(2009, {{ year_after_end() }}) t(y) UNION ALL      -- Memorial Day
        SELECT make_date(y, 9, 1) + INTERVAL ((8 - isodow(make_date(y, 9, 1))) % 7) DAY FROM range(2009, {{ year_after_end() }}) t(y)                  -- Labor Day
    )
)
SELECT w.hour_local, m.mode, coalesce(h.trips, 0) AS trips,
       hour(w.hour_local) AS hour_of_day, isodow(w.hour_local) AS dow,
       isodow(w.hour_local) >= 6 OR w.date_local IN (SELECT d::DATE FROM holidays) AS is_weekend_or_holiday,
       year(w.hour_local) AS year, month(w.hour_local) AS month,
       strftime(w.hour_local, '%G-%V') AS iso_week,
       w.* EXCLUDE (hour_local)
FROM {{ ref("dim_weather_hour") }} w
JOIN {{ ref("dim_mode_window") }} m ON w.hour_local >= m.first_month AND w.hour_local < m.end_month
LEFT JOIN {{ ref("fct_hourly") }} h ON h.hour_local = w.hour_local AND h.mode = m.mode
