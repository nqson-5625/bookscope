{% macro material_family(fmt) -%}
case when {{ fmt }} in ('EBOOK', 'PRINT_BOOK') then 'BOOK' else {{ fmt }} end
{%- endmacro %}
