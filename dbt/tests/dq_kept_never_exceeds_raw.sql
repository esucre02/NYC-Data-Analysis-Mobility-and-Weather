SELECT * FROM {{ ref('mart_data_quality') }} WHERE kept > raw_rows OR kept > kept_v1_rules
