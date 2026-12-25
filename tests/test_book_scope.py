"""Regression checks for the eight exact SPL codes and both detail scopes."""

from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, Mock, patch

from modules.book_formats import FORMATS
from modules.periods import FULL, SELECTED, PeriodScope
from modules.raw_snapshot import iter_rows, latest_complete_snapshot
from modules.source_ingestion.audit import audit_range, latest_usable_snapshot
from modules.source_ingestion.extract import ingest_month
from modules.source_ingestion.selection import cohort_file, ingest_cohort
from modules.trend_analytics import store as trends


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "BOOK": "PRINT_BOOK", "REGPRINT": "PRINT_BOOK", "LARGEPRINT": "PRINT_BOOK",
    "EBOOK": "EBOOK", "Ebook": "EBOOK", "AUDIOBOOK": "AUDIOBOOK",
    "Audiobook": "AUDIOBOOK", "COMIC": "COMIC",
}


def configuration():
    return (json.loads((ROOT / "configs/project_foundation.json").read_bytes())
            | json.loads((ROOT / "configs/source_ingestion.json").read_bytes()))


def sample_rows(period, codes):
    year, month = period.split("-")
    return [{":id": f"{period}-{code}", "title": "Same title", "creator": "Author",
             "materialtype": code, "checkouttype": "ILS", "checkouts": str(index),
             "usageclass": "Physical" if EXPECTED[code] == "PRINT_BOOK" else "Digital",
             "checkoutyear": year, "checkoutmonth": month}
            for index, code in enumerate(codes, 1)]


def simulate_month(root, config, period, codes, extra=(), config_hash="a" * 64):
    rows = sample_rows(period, codes)
    groups = [{k: r[k] for k in ("materialtype", "usageclass", "checkouts")}
              | {"row_count": "1"} for r in rows]
    groups += [{"materialtype": code, "usageclass": "Physical", "row_count": "1",
                "checkouts": "100"} for code in extra]
    total = {"row_count": str(len(rows)), "checkouts": str(sum(int(r["checkouts"]) for r in rows))}
    source = Mock()
    source.query.side_effect = [groups, [total], [total], rows]
    args = (source, config, period, root, config_hash)
    overview = ingest_month(*args, stream="monthly_overview")
    cohort = cohort_file(root, config) if config["detail_scope"] == SELECTED else None
    detail = ingest_month(*args, stream="book_details", cohort_path=cohort, overview_manifest=overview)
    return overview, detail, source


class BookScopeTests(unittest.TestCase):
    def test_scope_partitions_all_historical_codes(self):
        config = configuration()
        self.assertEqual(config["book_material_type_map"], EXPECTED)
        self.assertEqual(set(EXPECTED.values()), FORMATS)
        self.assertEqual(config["cohort_material_aliases"], {"Ebook": "EBOOK", "Audiobook": "AUDIOBOOK"})
        inventory = json.loads((ROOT / "docs/evidence/stage0_source_inventory_2026-12-23.json").read_bytes())
        summary = inventory["materialtype_inventory"]
        codes = summary["codes"]
        self.assertEqual(len(codes), summary["distinct_exact_codes"])
        self.assertCountEqual(summary["current_included_codes"], EXPECTED.keys())
        self.assertEqual(inventory["mapping_version"], config["mapping_version"])
        for row in codes:
            fmt = EXPECTED.get(row["materialtype"])
            self.assertEqual(row["format_key"], fmt)
            self.assertEqual(row["review_status"],
                             "INCLUDED_CURRENT_MAP" if fmt else "EXCLUDED_REVIEWED")
        self.assertEqual(summary["unreviewed_codes"], 0)
        excluded = config["reviewed_excluded_material_types"]
        self.assertEqual(len(excluded), 67)
        self.assertEqual(summary["current_reviewed_exclusion_codes_observed"], len(excluded))
        self.assertEqual(set(excluded), {r["materialtype"] for r in codes} - EXPECTED.keys())
        included = [r for r in codes if r["materialtype"] in EXPECTED]
        self.assertEqual(len(included), 8)
        self.assertEqual(sum(r["row_count"] for r in included), 40614838)
        self.assertEqual(sum(r["checkouts"] for r in included), 125739604)
        for col in ("row_count", "checkouts"):
            field = "rows" if col == "row_count" else col
            self.assertEqual(summary[f"current_map_{field}"], sum(r[col] for r in included))
            self.assertEqual(summary[f"all_source_{field}"], sum(r[col] for r in codes))

    def test_full_detail_reconciles_both_case_aliases_and_excludes_every_other_code(self):
        period = "2017-10"
        config = PeriodScope(period, period, FULL).apply(configuration())
        with TemporaryDirectory() as folder:
            root = Path(folder)
            overview, detail, source = simulate_month(
                root, config, period, EXPECTED, config["reviewed_excluded_material_types"])
            self.assertEqual(overview["format_totals"], detail["format_totals"])
            self.assertEqual({f: v["checkouts"] for f, v in detail["format_totals"].items()},
                             {"PRINT_BOOK": 6, "EBOOK": 9, "AUDIOBOOK": 13, "COMIC": 8})
            self.assertEqual(detail["aliased_material_row_count"], 2)
            for call in source.query.call_args_list[1:]:
                self.assertIn("materialtype IN (" + ", ".join(f"'{c}'" for c in EXPECTED) + ")",
                              call.args[0])
            path, _ = latest_complete_snapshot(root, "book_details", period, scope_id=FULL)
            self.assertEqual([r.source_payload["materialtype"] for r in iter_rows(path)], list(EXPECTED))
            report = audit_range(root, config)
            self.assertEqual(report["status"], "PASS", report["issues"])
            self.assertEqual(len(report["material_type_review"]), 75)
            old = dict(config, mapping_version="v1_2026_11_02")
            self.assertIsNone(latest_usable_snapshot(root, old, "book_details", period))

    def test_unseen_code_still_blocks_and_is_never_included_by_substring_or_case(self):
        period = "2024-01"
        config = PeriodScope(period, period, FULL).apply(configuration())
        with TemporaryDirectory() as folder:
            root = Path(folder)
            overview, _, _ = simulate_month(root, config, period, ["BOOK"], ["Book", "COMIC, ER"])
            self.assertEqual(overview["source_row_count"], 1)
            self.assertEqual(overview["unreviewed_material_types"], ["Book", "COMIC, ER"])
            self.assertEqual(audit_range(root, config)["status"], "BLOCKED")

    def test_cohort_is_versioned_and_matches_audiobook_alias_without_rewriting_raw(self):
        period = "2024-06"
        config = PeriodScope(period, period, SELECTED).apply(configuration())
        with TemporaryDirectory() as folder:
            root = Path(folder)
            path = cohort_file(root, config)
            self.assertNotEqual(path, cohort_file(root, dict(config, mapping_version="v1_2026_11_02")))
            source = Mock()
            source.query.return_value = [dict(sample_rows(period, ["AUDIOBOOK"])[0], annual_checkouts="3")]
            ingest_cohort(source, config, path)
            _, detail, _ = simulate_month(root, config, period, ["Audiobook", "BOOK"])
            self.assertEqual(detail["row_count"], 1)
            raw, _ = latest_complete_snapshot(root, "book_details", period, scope_id=SELECTED)
            self.assertEqual(next(iter_rows(raw)).source_payload["materialtype"], "Audiobook")
            self.assertEqual(audit_range(root, config)["status"], "PASS")

    def test_sparse_format_does_not_create_zeros_or_bridge_months(self):
        months = [date(2024, n, 1) for n in (1, 2, 3)]
        overview = [dict(month_start=m, format_key=f, checkouts=1)
                    for m in months for f in FORMATS if f != "COMIC" or m != months[1]]
        books = [dict(month_start=m, book_record_key="key", format_key="AUDIOBOOK",
                      observed=True, checkouts=1) for m in months]
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value.fetchall.side_effect = [overview, books]
        with patch.object(trends, "_months", return_value=months):
            result, _ = trends._compute(conn, "version", "rules", json.loads(trends.CONFIG.read_bytes()))
        self.assertEqual(len(result), 11)
        self.assertEqual([r["month_start"] for r in result if r["format_key"] == "COMIC"],
                         [months[0], months[2]])
