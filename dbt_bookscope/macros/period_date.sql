{% macro period_date(bound) -%}
  {# Absent variables yield no calendar and a blocked gate on a direct dbt build. #}
  (nullif('{{ var("resolved_period_" ~ bound, "") }}', '') || '-01')::date
{%- endmacro %}
