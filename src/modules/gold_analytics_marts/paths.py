"""Project paths and the immutable Gold model inventory."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DBT_PROJECT = ROOT / "dbt_bookscope"
MIGRATION = ROOT / "sql/gold/001_publications.sql"
FORMAT_MIGRATION = ROOT / "sql/migrations/002_book_formats.sql"

MODELS = (
    "dim_month", "dim_format", "dim_book_record", "monthly_overview",
    "book_monthly_stats", "book_monthly_features",
    "overview_source_lineage", "book_source_lineage",
)
VERSIONED_MODELS = MODELS[3:]
GOLD_CONTRACT_VERSION = "v2_2026_12_25"
IDENTITY_VERSION = "cohort_tuple_v2"
BUILD_LOCK_ID = 87261105
# Release inventory: any test change must update this digest deliberately.
GOLD_DATA_TEST_IDS_SHA256 = "0b9653540eea829e1b578a0e1daf8d11d954a5990339878ebe79d99a07d9b3d8"
GOLD_UNIT_TEST_IDS = frozenset({
    "unit_test.dbt_bookscope.book_monthly_features.book_features_missing_vs_zero",
})
