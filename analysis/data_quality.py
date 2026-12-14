"""Data-quality audit: what the stricter cleaning rules (v2) removed, by source, rule and year.

Reads mart_data_quality (one row per source file) and writes analysis/output/data_quality/ (CSV + chart).
A row can fail several rules, so the rule counts add up to more than the rows removed.
"""
import os
import pathlib

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "analysis/output/data_quality"
OUT.mkdir(parents=True, exist_ok=True)
con = duckdb.connect(os.environ.get("NM_DB", str(ROOT / "data/history.duckdb")), read_only=True)
RULES = ["fail_month", "fail_duration", "fail_distance", "fail_zone", "fail_speed", "fail_fare", "duplicates"]

by_mode = con.execute(f"""
    SELECT mode, count(*) AS files, sum(raw_rows) AS raw_rows, sum(kept) AS kept, sum(raw_rows - kept) AS removed,
           round(100.0 * sum(raw_rows - kept) / sum(raw_rows), 2) AS removed_pct,
           sum(kept_v1_rules) - sum(kept) AS removed_beyond_v1,
           {", ".join(f"round(100.0 * sum({r}) / sum(raw_rows), 3) AS {r}_pct" for r in RULES)},
           sum(info_negative_app_fare) AS info_negative_app_fare, sum(info_missing_pickup_zone) AS info_missing_pickup_zone
    FROM mart_data_quality GROUP BY 1 ORDER BY raw_rows DESC""").df()
by_mode.to_csv(OUT / "removed_by_mode.csv", index=False)

by_year = con.execute("""
    SELECT mode, year(month) AS year, sum(raw_rows) AS raw_rows, sum(kept) AS kept,
           round(100.0 * sum(raw_rows - kept) / sum(raw_rows), 2) AS removed_pct
    FROM mart_data_quality GROUP BY 1, 2 ORDER BY 1, 2""").df()
by_year.to_csv(OUT / "removed_by_year.csv", index=False)

worst = con.execute("""
    SELECT job, raw_rows, kept, removed_pct FROM mart_data_quality WHERE raw_rows > 10000 ORDER BY removed_pct DESC LIMIT 15""").df()
worst.to_csv(OUT / "worst_files.csv", index=False)

total = con.execute("SELECT sum(raw_rows), sum(kept), sum(kept_v1_rules) FROM mart_data_quality").fetchone()
print(f"raw {total[0]:,}  kept {total[1]:,}  removed {total[0] - total[1]:,} ({100 * (total[0] - total[1]) / total[0]:.2f}%)  "
      f"removed beyond the v1 rules {total[2] - total[1]:,}")
print(by_mode.to_string(index=False))
print(worst.to_string(index=False))

fig, ax = plt.subplots(figsize=(9, 4.5))
for mode, g in by_year.groupby("mode"):
    ax.plot(g.year, g.removed_pct, marker="o", ms=3, label=mode.replace("_", " "))
ax.set_ylabel("% of raw rows removed"); ax.set_title("Rows removed by the cleaning rules, by source and year")
ax.grid(alpha=.3); ax.legend(fontsize=8, ncol=3)
fig.tight_layout(); fig.savefig(OUT / "removed_by_year.png", dpi=150)
