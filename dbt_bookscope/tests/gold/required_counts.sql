{{ config(tags=['gold']) }}

with expected as (
  select
    (select count(*) from ops.gold_build_pins
     where build_id = '{{ var("gold_build_id", "00000000-0000-0000-0000-000000000000") }}'::uuid) as pins,
    (select count(*) from generate_series({{ period_date('start') }}, {{ period_date('end') }},
                                          interval '1 month')) as expected_months,
    (select count(distinct (month_start, format_key)) from {{ ref('overview_source_lineage') }}) as expected_overview,
    (select count(distinct book_record_key) from {{ ref('book_source_lineage') }}) as expected_books,
    (select count(*) from {{ ref('dim_book_record') }}) as books
), actual as (
  select (select count(*) from {{ ref('dim_month') }}) as months,
         (select count(*) from {{ ref('dim_format') }}) as formats,
         (select count(*) from {{ ref('monthly_overview') }}) as overview_rows,
         (select count(*) from {{ ref('book_monthly_features') }}) as feature_rows,
         (select count(*) from {{ ref('book_monthly_stats') }}) as book_rows,
         (select count(*) from {{ ref('overview_source_lineage') }}) as overview_lineage,
         (select count(*) from {{ ref('book_source_lineage') }}) as book_lineage
)
select * from expected cross join actual
where expected_months = 0 or pins <> expected_months * 2 or months <> expected_months
   or formats <> 4 or books <> expected_books
   or overview_rows <> expected_overview or feature_rows <> books * expected_months
   or overview_lineage = 0 or (book_rows = 0) <> (book_lineage = 0)
