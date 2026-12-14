-- flags any source file where cleaning removed more than 15% of rows: a sign of a schema or parsing problem
{{ config(severity = 'warn') }}
SELECT * FROM {{ ref('mart_data_quality') }} WHERE removed_pct > 15 AND raw_rows > 10000
