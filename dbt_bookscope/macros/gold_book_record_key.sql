{% macro gold_material_code(material) -%}
case {{ material }}
    when 'Ebook' then 'EBOOK'
    when 'Audiobook' then 'AUDIOBOOK'
    else {{ material }}
end
{%- endmacro %}

{% macro gold_book_record_key(title, creator, material, checkout_type) -%}
encode(sha256(convert_to(jsonb_build_array(
    '{{ var("gold_identity_version") }}', {{ title }}, {{ creator }},
    {{ gold_material_code(material) }},
    {{ checkout_type }}
)::text, 'UTF8')), 'hex')
{%- endmacro %}
