import os
from datetime import date
from decimal import Decimal
from pathlib import Path
import unittest

from dotenv import load_dotenv
from psycopg.rows import dict_row
from streamlit.testing.v1 import AppTest

from modules.bronze_loading import connect_database
from modules.dashboard import data
from modules.dashboard.presentation import chart_values, monthly_totals, totals


ROOT = Path(__file__).resolve().parents[1]


class DashboardTotalsTests(unittest.TestCase):
    def test_chart_keeps_months_with_missing_or_partial_data_and_observed_zero(self):
        start, end = date(2024, 11, 1), date(2025, 2, 1)
        rows = [{"month_start": start, "format_key": "EBOOK", "checkouts": 0},
                {"month_start": start, "format_key": "PRINT_BOOK", "checkouts": 0},
                {"month_start": date(2025, 1, 1), "format_key": "EBOOK", "checkouts": 7},
                {"month_start": end, "format_key": "PRINT_BOOK", "checkouts": 3},
                {"month_start": end, "format_key": "EBOOK", "checkouts": 9}]
        series = monthly_totals(rows, ("EBOOK", "PRINT_BOOK"), start, end)
        eligible = monthly_totals(rows, ("EBOOK", "PRINT_BOOK"), start, end, all_eligible=True)
        self.assertEqual([r["checkouts"] for r in eligible], [0, None, 7, 12])
        points = chart_values(series, by_format=False, average=False)
        self.assertEqual([p["count"] for p in points], [0, None, None, 12])
        self.assertEqual([p["month"] for p in points],
                         ["2024-11-01", "2024-12-01", "2025-01-01", "2025-02-01"])
        self.assertTrue(all(p["value"] is None for p in chart_values(series, by_format=False, average=True)))

    def test_three_month_mean_is_separate_per_format_and_requires_consecutive_months(self):
        months = [date(2024, 11, 1), date(2024, 12, 1), date(2025, 1, 1), date(2025, 3, 1)]
        rows = [{"month_start": month, "format_key": fmt, "checkouts": amount}
                for fmt, counts in (("EBOOK", [0, 6, 3, 5]), ("PRINT_BOOK", [9, 9, 12, 7]))
                for month, amount in zip(months, counts)]
        points = chart_values(rows, by_format=True, average=True)
        self.assertEqual([(p["month"], p["format"], p["value"]) for p in points if p["value"] is not None],
                         [("2025-01-01", "Sách điện tử", 3), ("2025-01-01", "Sách in", 10)])

    def test_monthly_change_uses_totals_and_exact_calendar_months(self):
        def rows(month, ebook, paper):
            return [{"month_start": month, "format_key": fmt, "checkouts": count}
                    for fmt, count in (("EBOOK", ebook), ("PRINT_BOOK", paper))]

        april, may, june = (date(2025, m, 1) for m in (4, 5, 6))
        values = rows(april, 5, 15) + rows(may, 20, 20) + rows(june, 20, 40)
        self.assertEqual(totals(values, ("EBOOK", "PRINT_BOOK"), april, june),
                         (120, 60, (Decimal("0.5"), "OK"), (None, "INSUFFICIENT_HISTORY")))
        self.assertEqual(totals(values[:2] + values[4:], ("EBOOK",), april, june),
                         (None, 20, (None, "INSUFFICIENT_HISTORY"), (None, "INSUFFICIENT_HISTORY")))

    def test_zero_is_observed_and_zero_baseline_has_no_percentage(self):
        may, june = date(2025, 5, 1), date(2025, 6, 1)
        values = [{"month_start": may, "format_key": "EBOOK", "checkouts": 0},
                  {"month_start": june, "format_key": "EBOOK", "checkouts": 12}]
        self.assertEqual(totals(values, ("EBOOK",), may, june),
                         (12, 12, (None, "NEW_ACTIVITY"), (None, "INSUFFICIENT_HISTORY")))


@unittest.skipUnless(os.environ.get("BOOKSCOPE_TEST_DB") == "1",
                     "set BOOKSCOPE_TEST_DB=1 for PostgreSQL integration")
class DashboardPostgresTests(unittest.TestCase):
    def setUp(self):
        load_dotenv(ROOT / ".env")
        self.pin = data.publication()
        self.assertIsNotNone(self.pin.score, "a complete publication is required")

    def test_dashboard_retains_complete_version_if_gold_pointer_moves_first(self):
        with connect_database() as conn, conn.transaction(force_rollback=True), conn.cursor(row_factory=dict_row) as cur:
            alternate = cur.execute("""SELECT data_version FROM ops.data_publications
                WHERE status='PUBLISHED' AND data_version<>%s ORDER BY published_at DESC LIMIT 1""",
                                    (self.pin.current_gold,)).fetchone()
            if alternate is None:
                self.skipTest("requires a second historical Gold publication")
            self.assertEqual(cur.execute("UPDATE ops.current_publication SET data_version=%s WHERE id=1",
                                         (alternate["data_version"],)).rowcount, 1)
            fallback = data.resolve_publication(cur)
            self.assertTrue(fallback.waiting_for_decision)
            self.assertEqual(fallback.current_gold, alternate["data_version"])
            self.assertEqual(fallback.decision_key, self.pin.decision_key)
            self.assertEqual(data.overview(fallback), data.overview(self.pin))
            self.assertEqual(data.cohort_summary(fallback, date(2025, 12, 1), "EBOOK"),
                             data.cohort_summary(self.pin, date(2025, 12, 1), "EBOOK"))
        self.assertEqual(data.publication(), self.pin)

    def test_cohort_metrics_follow_month_and_format_on_both_pages(self):
        months = data.calendar(self.pin, decision=True)[:2]
        with data.reader() as cur:
            expected = cur.execute("""SELECT o.month_start,o.format_key,
                    count(DISTINCT s.book_record_key) AS records,
                    coalesce(sum(s.checkouts),0)::numeric / nullif(o.checkouts,0) AS coverage
                FROM gold.monthly_overview o LEFT JOIN gold.book_monthly_stats s
                  ON (s.data_version,s.month_start,s.format_key)=(o.data_version,o.month_start,o.format_key)
                  AND s.scope_id='SELECTED_DETAIL'
                WHERE o.data_version=%s AND o.scope_id='ALL_ELIGIBLE_AGG' AND o.month_start=ANY(%s)
                GROUP BY o.month_start,o.format_key,o.checkouts ORDER BY o.month_start,o.format_key
            """, (self.pin.data_version, months)).fetchall()
        self.assertTrue(expected)
        for page, prefix in (("explorer_page", "books"), ("decision_page", "decision")):
            app = AppTest.from_string(f"""from modules.dashboard.data import publication
from modules.dashboard.pages import {page}
{page}(publication())""", default_timeout=30).run()
            for row in expected:
                month, fmt = row["month_start"], row["format_key"]
                with self.subTest(page=page, month=month, format=fmt):
                    app.selectbox(key=f"{prefix}_month").select(month)
                    app.selectbox(key=f"{prefix}_format").select(fmt).run()
                    self.assertFalse(app.exception or app.error)
                    metrics = {item.label: item.value for item in app.metric}
                    self.assertEqual(metrics["Bản ghi cohort có quan sát"],
                                     format(row["records"], ",d").replace(",", "."))
                    self.assertEqual(metrics["Độ phủ lượt mượn của cohort"],
                                     "—" if row["coverage"] is None
                                     else format(row["coverage"], ".2%").replace(".", ","))
            before = [item.value for item in app.metric[:2]]
            app.text_input[0].input("no matching book 9f3a67").run()
            self.assertFalse(app.exception or app.error)
            self.assertEqual([item.value for item in app.metric[:2]], before)

    def test_overview_modes_preserve_kpis_and_follow_the_period_and_format(self):
        app = AppTest.from_string("""from modules.dashboard.data import publication
from modules.dashboard.pages import overview_page
overview_page(publication())""", default_timeout=30).run()
        self.assertFalse(app.exception or app.error)
        self.assertTrue(app.warning)
        before = [item.value for item in app.metric]
        app.get("button_group")[0].select("Theo định dạng").run()
        app.checkbox[0].uncheck().run()
        self.assertFalse(app.exception or app.error)
        self.assertEqual([item.value for item in app.metric], before)
        end, start = data.calendar(self.pin)[:2]
        app.select_slider[0].set_range(start, end)
        app.selectbox[0].select("EBOOK").run()
        self.assertFalse(app.exception or app.error or app.warning)
        with data.reader() as cur:
            expected = cur.execute("""SELECT sum(checkouts) AS checkouts
                FROM gold.overview_source_lineage
                WHERE data_version=%s AND format_key='EBOOK' AND month_start BETWEEN %s AND %s
            """, (self.pin.data_version, start, end)).fetchone()
        self.assertEqual(app.metric[0].value, format(expected["checkouts"], ",").replace(",", "."))
        self.assertEqual(len(app.dataframe[0].value), 2)

    def test_landing_and_reports_render_current_publication_and_decision_gates_incident(self):
        entry = ROOT / "src/modules/dashboard/app.py"
        home = AppTest.from_file(entry, default_timeout=30).run()
        self.assertFalse(home.exception or home.error)
        self.assertEqual(home.metric[0].label, "Tổng lượt mượn")
        markup = "".join(item.proto.body for item in home.get("html"))
        for path in ("overview", "books", "decision", "reliability"):
            self.assertIn(f'href="./{path}"', markup)
            self.assertIn(f'src="./app/static/{path}.png"', markup)
            self.assertTrue((entry.parent / "static" / f"{path}.png").is_file())
        for page in ("explorer_page", "reliability_page", "decision_page"):
            script = f"""from modules.dashboard.data import publication
from modules.dashboard.pages import {page}
{page}(publication())"""
            app = AppTest.from_string(script, default_timeout=30).run()
            self.assertFalse(app.exception or app.error, page)
            self.assertTrue(app.dataframe, page)
            if page == "explorer_page":
                title = app.dataframe[0].value.iloc[0]["Tên sách"]
                app.text_input[0].input(title).run()
                self.assertFalse(app.exception or app.error)
                self.assertIn(title, list(app.dataframe[0].value["Tên sách"]))
                app.selectbox(key="books_window").select(12).run()
                self.assertEqual(len(app.dataframe[1].value), 12)

        incident = data.incidents(self.pin)[0]
        app.selectbox(key="decision_format").select(incident["context_formats"][0])
        app.selectbox(key="decision_month").select(incident["start_month"]).run()
        self.assertFalse(app.exception or app.error)
        counts = app.dataframe[0].value
        self.assertIn("Thiếu dữ liệu đáng tin cậy", list(counts["Độ tin cậy"]))
        self.assertEqual(len(app.metric), 2)  # Cohort context remains visible when scores are gated.

    def test_pipeline_history_displays_persisted_runs_and_step_details(self):
        facts = data.reliability(self.pin)
        if not facts["runs"]:
            self.skipTest("requires a recorded pipeline run")
        app = AppTest.from_string("""from modules.dashboard.data import publication
from modules.dashboard.pages import reliability_page
reliability_page(publication())""", default_timeout=30).run()
        self.assertFalse(app.exception or app.error)
        run_table = next(item.value for item in app.dataframe if "Thao tác" in item.value)
        self.assertEqual(list(run_table["Mã lần chạy"]), [row["run_id"] for row in facts["runs"]])
        for run in facts["runs"]:
            app.selectbox(key="pipeline_run").select(run["run_id"]).run()
            self.assertFalse(app.exception or app.error)
            expected = [row for row in facts["steps"] if row["run_id"] == run["run_id"]]
            if not expected:
                continue
            displayed = next(item.value for item in app.dataframe if "Bước" in item.value)
            self.assertEqual(list(displayed["Bước"]), [row["step_name"] for row in expected])
            self.assertEqual(list(displayed["Trạng thái"]), [row["status"] for row in expected])
            self.assertEqual(list(displayed["Thời gian (giây)"]), [row["elapsed_seconds"] for row in expected])
            self.assertIn("Bắt đầu (giờ Việt Nam)", displayed)
            self.assertIn("Kết thúc (giờ Việt Nam)", displayed)
            self.assertIn("Chi tiết lỗi", displayed)


if __name__ == "__main__":
    unittest.main()
