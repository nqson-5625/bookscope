{{ config(materialized='table') }}

select materialtype_raw, format_key, '{{ var("silver_mapping_version") }}'::text as mapping_version,
       {{ material_family('format_key') }} as material_family
from (values
  {% for code, fmt in var("book_material_type_map", {}).items() %}
    ('{{ code | replace("'", "''") }}', '{{ fmt | replace("'", "''") }}'){% if not loop.last %},{% endif %}
  {% else %}
    (null::text, null::text)
  {% endfor %}
) as mapping(materialtype_raw, format_key)
where materialtype_raw is not null
