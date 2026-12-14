{# End of the study window: the first day of the current month unless --vars sets end_ts, so a monthly run picks up last month. #}
{% macro end_ts() %}{{ var('end_ts', modules.datetime.date.today().replace(day=1).strftime('%Y-%m-%d 00:00:00')) }}{% endmacro %}
{% macro year_after_end() %}{{ (end_ts()[:4] | int) + 1 }}{% endmacro %}
