"""Offline coverage for dynamic SPL calendars and unfiltered source detail."""

from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from modules.data_quality.coverage import record_coverage
from modules.periods import (FULL, LATEST, OVERVIEW, SELECTED, PeriodScope,
                             last_closed_month, resolve_period)
from modules.pipeline_runner.runner import PipelineRunner
from modules.raw_snapshot import latest_complete_snapshot, iter_rows
from modules.source_ingestion.audit import audit_range, latest_usable_snapshot
from modules.source_ingestion.extract import ingest_month
from modules.source_ingestion.selection import latest_source_month


CONFIG = {
    "history_start_month": "2005-04", "period_start": "2023-01",
    "period_end_policy": LATEST, "detail_scope": SELECTED,
    "dataset_id": "test", "source_url": "https://example.test",
    "book_material_type_map": {"BOOK": "PRINT_BOOK"}, "mapping_version": "v1",
}


class PeriodTests(unittest.TestCase):
    def test_boundaries_and_late_source(self):
        today = date(2031, 1, 1)
        self.assertEqual(last_closed_month(today), "2030-12")
        source = Mock(return_value="2030-10")
        period = resolve_period(CONFIG, detail_scope=FULL, latest=source, today=today)
        source.assert_called_once_with("2030-12")
        self.assertEqual((period.start, period.end, period.expected_count),
                         ("2005-04", "2030-10", 614))
        one = resolve_period(CONFIG, "2005-04", "2005-04", latest=source, today=today)
        self.assertEqual(one.months, ("2005-04",))
        self.assertEqual(one.expected_count, 2)
        self.assertEqual(source.call_count, 1)
        for start, end in (("2005-03", "2005-04"), ("2023-01", "2031-01"),
                           ("2025-09", "2025-08"), ("2025-13", "2026-02")):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                resolve_period(CONFIG, start, end, today=today)

    def test_selection_requires_exact_pairs_and_no_gaps(self):
        period = PeriodScope("2024-12", "2025-01", FULL)
        rows = [{"stream": stream, "scope_id": scope, "month_start": month + "-01"}
                for month in period.months
                for stream, scope in (("monthly_overview", OVERVIEW), ("book_details", FULL))]
        self.assertEqual(PeriodScope.from_selection(rows), period)
        for invalid in (rows[:-1], rows[:-1] + rows[:1],
                        [*rows[:-1], dict(rows[-1], scope_id=SELECTED)],
                        [*rows[:2], *(dict(r, month_start="2025-02-01") for r in rows[2:])]):
            self.assertFalse(period.matches(invalid))
            with self.assertRaises(ValueError):
                PeriodScope.from_selection(invalid)

    def test_watermark_query_fails_closed(self):
        client = Mock()
        row = dict(checkoutyear="2029", checkoutmonth="7", row_count="10")
        client.query.return_value = [row]
        self.assertEqual(latest_source_month(client, "2029-09"), "2029-07")
        self.assertIn("checkoutmonth <= 9", client.query.call_args.args[0])
        for invalid in ([], [dict(row, row_count="0")], [dict(row, checkoutmonth="10")]):
            client.query.return_value = invalid
            with self.assertRaises(ValueError):
                latest_source_month(client, "2029-09")

    @patch("modules.pipeline_runner.runner.SodaClient")
    def test_resume_freezes_source_end_scope_and_children(self, client):
        client.return_value.query.return_value = [dict(checkoutyear="2025", checkoutmonth="4", row_count="8")]
        details = PipelineRunner(start="2022-12", detail_scope=FULL).plan()
        resumed = PipelineRunner()
        resumed._restore(details)
        for step in ("ingestion", "bronze", "silver", "data_quality", "gold"):
            command, _ = resumed._command(step)
            for flag, value in (("--start", "2022-12"), ("--end", "2025-04"), ("--detail-scope", FULL)):
                self.assertEqual(command[command.index(flag) + 1], value)
        client.return_value.query.assert_called_once()
        for mismatch in ({"detail_scope": SELECTED}, {"end": "2025-05"}, {"start": "2023-01"}):
            with self.assertRaisesRegex(ValueError, "resume scope"):
                PipelineRunner(**mismatch)._restore(details)


class FullDetailTests(unittest.TestCase):
    def test_paginated_detail_without_cohort_retains_duplicate_metadata_and_zero(self):
        config = PeriodScope("2005-04", "2005-04", FULL).apply(CONFIG)
        source = Mock()
        total = {"row_count": "2", "checkouts": "3"}
        row = dict(title="One", checkouttype="ILS", materialtype="BOOK", usageclass="Physical",
                   checkoutyear="2005", checkoutmonth="4")
        source.query.side_effect = [
            [dict(total, materialtype="BOOK", usageclass="Physical")], [total], [total],
            [{**row, ":id": "1", "checkouts": "3"}], [{**row, ":id": "2", "checkouts": "0"}]]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            args = (source, config, "2005-04", root, "a" * 64)
            overview = ingest_month(*args, stream="monthly_overview")
            manifest = ingest_month(*args, stream="book_details", page_size=1,
                                    overview_manifest=overview)
            self.assertNotIn("cohort_sha256", manifest)
            self.assertEqual(manifest["format_totals"], overview["format_totals"])
            self.assertEqual(audit_range(root, config)["status"], "PASS")
            self.assertEqual(latest_usable_snapshot(root, config, "book_details", "2005-04"), manifest)
            path, _ = latest_complete_snapshot(root, "book_details", "2005-04", scope_id=FULL)
            self.assertEqual([r.source_payload[":id"] for r in iter_rows(path)], ["1", "2"])
            with self.assertRaises(FileNotFoundError):
                latest_complete_snapshot(root, "book_details", "2005-04", scope_id=SELECTED)

    def test_full_coverage_blocks_dropped_zero_checkout_row(self):
        month = date(2005, 4, 1)
        rows = [{"stream": stream, "month_start": month, "snapshot_id": stream}
                for stream in ("monthly_overview", "book_details")]
        stats = {("monthly_overview", "PRINT_BOOK"): {"source_rows": 2, "checkouts": 3},
                 ("book_details", "PRINT_BOOK"): {"rows": 1, "checkouts": 3}}
        results = []
        record_coverage(results, rows, {("monthly_overview", "2005-04"): {"PRINT_BOOK": {}}},
                        stats, "2005-04", FULL)
        self.assertEqual([r["metric_code"] for r in results if r["status"] == "BLOCK"],
                         ["FULL_DETAIL_ROWS"])
