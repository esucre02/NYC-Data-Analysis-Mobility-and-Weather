{% macro agg(table) %}read_parquet('{{ var("agg_path") }}/{{ table }}/*.parquet', union_by_name = true){% endmacro %}
