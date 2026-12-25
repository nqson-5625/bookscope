{{ config(materialized='table', tags=['gold']) }}

select format_key, format_label, {{ material_family('format_key') }} as material_family
from (values ('EBOOK'::text, 'Ebook'::text),
             ('PRINT_BOOK'::text, 'Print book'::text),
             ('AUDIOBOOK'::text, 'Audiobook'::text),
             ('COMIC'::text, 'Comic'::text)) as f(format_key, format_label)
