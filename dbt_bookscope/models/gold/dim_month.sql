{{ config(materialized='table', tags=['gold']) }}

select m.month_start::date as month_start,
       extract(year from m.month_start)::smallint as year_number,
       extract(month from m.month_start)::smallint as month_number,
       to_char(m.month_start, 'YYYY-MM') as year_month
from generate_series({{ period_date('start') }}, {{ period_date('end') }},
                     interval '1 month') as m(month_start)
