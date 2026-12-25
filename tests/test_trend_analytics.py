"""Evidence rules for calendar-aware trend and robust anomaly results."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from copy import deepcopy
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from dotenv import load_dotenv
import psycopg

from modules.bronze_loading import connect_database
from modules.trend_analytics.analysis import analyze_series, load_policy
from modules.trend_analytics import store as trend_store
from modules.trend_analytics.store import CONFIG, ROOT, replay, result_digest, run, validate


class TrendAnalyticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(CONFIG.read_text(encoding="utf-8"))
        cls.book = load_policy(cls.config, "book")

    def test_growth_uses_six_calendar_months_and_no_future_values(self):
        values = [10, 20, 30, 20, 30, 40]
        rows = analyze_series(values, self.book)
        self.assertEqual(rows[5]["growth_status"], "OK")
        self.assertEqual(rows[5]["growth_3m"], Decimal("0.500000"))
        self.assertEqual(rows[5]["trend_label"], "RISING")
        self.assertEqual(rows, analyze_series(values + [1000], self.book)[:6])

    def test_missing_month_breaks_growth_and_anomaly_history(self):
        values = [10, 12, 11, None, 12, 14, 16, 18, 20, 22, 24]
        rows = analyze_series(values, self.book)
        self.assertEqual(rows[3]["trend_label"], "MISSING")
        self.assertEqual(rows[8]["growth_status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(rows[10]["history_months"], 6)
        self.assertEqual(rows[10]["anomaly_status"], "NONE")

    def test_zero_is_observed_but_undefined_growth_is_not_infinite(self):
        rows = analyze_series([0, 0, 0, 0, 0, 5], self.book)
        self.assertIsNone(rows[5]["growth_3m"])
        self.assertEqual(rows[5]["growth_status"], "NEW_ACTIVITY")
        self.assertEqual(rows[5]["trend_label"], "LOW_VOLUME")
        all_zero = analyze_series([0] * 6, self.book)
        self.assertEqual(all_zero[5]["growth_status"], "NO_ACTIVITY")
        self.assertEqual(all_zero[5]["trend_label"], "NO_ACTIVITY")
        self.assertEqual(all_zero[5]["anomaly_status"], "INSUFFICIENT_HISTORY")

    def test_robust_anomaly_requires_mad_and_absolute_delta(self):
        values = [10, 12, 11, 13, 9, 10, 100]
        row = analyze_series(values, self.book)[-1]
        self.assertEqual(row["baseline_median"], Decimal("10.5"))
        self.assertEqual(row["baseline_mad"], Decimal("1"))
        self.assertEqual(row["anomaly_status"], "HIGH")
        same = analyze_series([10] * 6 + [100], self.book)[-1]
        self.assertEqual(same["anomaly_status"], "ZERO_MAD")
        self.assertIsNone(same["robust_z"])
        strict = deepcopy(self.config)
        strict["book"]["anomaly_min_absolute_delta"] = 1000
        self.assertEqual(analyze_series(values, load_policy(strict, "book"))[-1]
                         ["anomaly_status"], "NONE")

    def test_invalid_values_and_thresholds_are_rejected(self):
        with self.assertRaises(ValueError):
            analyze_series([1, -1], self.book)
        bad = deepcopy(self.config)
        bad["minimum_history_months"] = 2
        with self.assertRaises(ValueError):
            load_policy(bad, "overview")

    def test_result_digest_is_order_and_value_sensitive(self):
        row = {"month": "2025-01", "growth": Decimal("0.500000")}
        first = result_digest([row], [])
        self.assertEqual(first, result_digest([dict(row)], []))
        self.assertNotEqual(first, result_digest([], [row]))
        self.assertNotEqual(first, result_digest([{**row, "growth": Decimal("0.6")}], []))


@unittest.skipUnless(os.environ.get("BOOKSCOPE_TEST_DB") == "1",
                     "set BOOKSCOPE_TEST_DB=1 for PostgreSQL integration")
class TrendPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_dotenv(ROOT / ".env")
        cls.conn = connect_database()
        row = cls.conn.execute("""SELECT c.data_version,c.rules_version
            FROM ops.current_trend_run c JOIN ops.current_publication p
            ON p.data_version=c.data_version WHERE c.id=1 AND p.id=1""").fetchone()
        if row is None:
            raise AssertionError("current trend publication required")
        cls.version, cls.rules = row[0].strip(), row[1]
        cls.overview = cls.conn.execute("""SELECT month_start,format_key,checkouts
            FROM gold.monthly_overview WHERE data_version=%s""", (cls.version,)).fetchall()
        cls.book_count = cls.conn.execute("""SELECT count(*) FROM gold.book_monthly_features
            WHERE data_version=%s""", (cls.version,)).fetchone()[0]

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_current_views_reconcile_to_gold_and_replay(self):
        c = self.conn
        report = validate(c, self.version, self.rules)
        self.assertTrue(self.overview)
        self.assertGreater(self.book_count, 0)
        self.assertEqual((report["overview_count"], report["book_count"]),
                         (len(self.overview), self.book_count))
        self.assertCountEqual(c.execute("""SELECT month_start,format_key,checkouts
            FROM ds.current_overview_trends""").fetchall(), self.overview)
        self.assertEqual(c.execute("SELECT count(*) FROM ds.current_book_trends").fetchone()[0],
                         self.book_count)
        mismatches = c.execute("""SELECT count(*) FROM ds.current_book_trends t
            JOIN gold.book_monthly_features g USING(data_version,book_record_key,month_start)
            WHERE t.checkouts IS DISTINCT FROM g.checkouts
               OR t.observed IS DISTINCT FROM g.observed
               OR t.format_key IS DISTINCT FROM g.format_key""").fetchone()[0]
        self.assertEqual(mismatches, 0)
        self.assertEqual(replay(c, version=self.version)["outcome"], "REPRODUCED")
        self.assertEqual(run(c)["outcome"], "REUSED")

    def test_six_month_growth_matches_independent_sql_windows(self):
        mismatches = self.conn.execute("""WITH spans AS (
            SELECT data_version,book_record_key,month_start,checkouts,
              count(checkouts) OVER previous AS previous_count,
              sum(checkouts) OVER previous AS previous_sum,
              count(checkouts) OVER recent AS recent_count,
              sum(checkouts) OVER recent AS recent_sum
            FROM gold.book_monthly_features WHERE data_version=%s
            WINDOW previous AS (PARTITION BY book_record_key ORDER BY month_start
                                ROWS BETWEEN 5 PRECEDING AND 3 PRECEDING),
                   recent AS (PARTITION BY book_record_key ORDER BY month_start
                              ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
        ) SELECT count(*) FROM spans s
          JOIN ds.book_trends t USING(data_version,book_record_key,month_start)
          WHERE t.rules_version=%s AND (
            t.growth_status IS DISTINCT FROM CASE
              WHEN s.checkouts IS NULL THEN 'MISSING'
              WHEN s.previous_count <> 3 OR s.recent_count <> 3
                THEN 'INSUFFICIENT_HISTORY'
              WHEN s.previous_sum = 0 AND s.recent_sum > 0 THEN 'NEW_ACTIVITY'
              WHEN s.previous_sum = 0 THEN 'NO_ACTIVITY'
              ELSE 'OK' END
            OR CASE WHEN s.previous_count = 3 AND s.recent_count = 3
                     AND s.previous_sum > 0
              THEN t.growth_3m IS NULL OR abs(t.growth_3m -
                   ((s.recent_sum-s.previous_sum)::numeric/s.previous_sum)) > 0.000001
              ELSE t.growth_3m IS NOT NULL END
          )""", (self.version, self.rules)).fetchone()[0]
        self.assertEqual(mismatches, 0)

    def test_succeeded_rows_and_metadata_are_immutable(self):
        c = self.conn
        key = c.execute("""SELECT month_start,format_key FROM ds.current_overview_trends
            ORDER BY month_start,format_key LIMIT 1""").fetchone()
        book_key = c.execute("""SELECT book_record_key,month_start FROM ds.current_book_trends
            ORDER BY book_record_key,month_start LIMIT 1""").fetchone()
        attempts = [
            ("""UPDATE ds.overview_trends SET checkouts=checkouts+1
                WHERE data_version=%s AND rules_version=%s
                  AND month_start=%s AND format_key=%s""",
             (self.version, self.rules, *key)),
            ("""DELETE FROM ds.overview_trends WHERE data_version=%s
                AND rules_version=%s AND month_start=%s AND format_key=%s""",
             (self.version, self.rules, *key)),
            ("""UPDATE ds.book_trends SET checkouts=checkouts
                WHERE data_version=%s AND rules_version=%s
                  AND book_record_key=%s AND month_start=%s""",
             (self.version, self.rules, *book_key)),
            ("""INSERT INTO ds.overview_trends
                SELECT * FROM ds.overview_trends WHERE data_version=%s
                AND rules_version=%s AND month_start=%s AND format_key=%s""",
             (self.version, self.rules, *key)),
            ("""UPDATE ops.trend_runs SET error_text='changed'
                WHERE data_version=%s AND rules_version=%s""",
             (self.version, self.rules)),
        ]
        for query, params in attempts:
            with self.subTest(query=query.split()[0]):
                with self.assertRaises(psycopg.Error):
                    with c.transaction():
                        c.execute(query, params)
        with self.assertRaises(psycopg.Error):
            with c.transaction():
                c.execute("TRUNCATE ds.book_trends")
        self.assertEqual(validate(c, self.version, self.rules)["overview_count"], len(self.overview))

    def test_failed_partial_insert_rolls_back_and_keeps_pointer(self):
        c = self.conn
        trial_rules = "trend_acceptance_" + uuid4().hex
        trial_config = json.loads(CONFIG.read_text(encoding="utf-8"))
        trial_config["rules_version"] = trial_rules
        pointer_before = c.execute("""SELECT data_version,rules_version
            FROM ops.current_trend_run WHERE id=1""").fetchone()
        original = trend_store._insert_rows

        def inject(conn, table, columns, rows):
            if table == "book_trends":
                raise RuntimeError("injected book insert failure")
            original(conn, table, columns, rows)

        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "trial.json"
            config_path.write_text(json.dumps(trial_config), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "injected book insert failure"):
                with c.transaction():
                    with patch("modules.trend_analytics.store._insert_rows", side_effect=inject):
                        run(c, config_path=config_path)
        self.assertEqual(c.execute("""SELECT data_version,rules_version
            FROM ops.current_trend_run WHERE id=1""").fetchone(), pointer_before)
        self.assertEqual(c.execute("""SELECT count(*) FROM ops.trend_runs
            WHERE data_version=%s AND rules_version=%s""",
            (self.version, trial_rules)).fetchone()[0], 0)
        self.assertEqual(c.execute("""SELECT count(*) FROM ds.overview_trends
            WHERE data_version=%s AND rules_version=%s""",
            (self.version, trial_rules)).fetchone()[0], 0)

    def test_pointer_rejects_failed_run(self):
        c = self.conn
        hashes = c.execute("""SELECT gold_output_sha256,config_sha256,code_sha256
            FROM ops.trend_runs WHERE data_version=%s AND rules_version=%s""",
            (self.version, self.rules)).fetchone()
        with self.assertRaises(psycopg.Error):
            with c.transaction():
                c.execute("""INSERT INTO ops.trend_runs
                    (data_version,rules_version,status,gold_output_sha256,
                     config_sha256,code_sha256)
                    VALUES (%s,'trend_acceptance_failed','FAILED',%s,%s,%s)""",
                    (self.version, *hashes))
                c.execute("""UPDATE ops.current_trend_run SET
                    rules_version='trend_acceptance_failed' WHERE id=1""")
        self.assertEqual(c.execute("SELECT rules_version FROM ops.current_trend_run WHERE id=1"
                                   ).fetchone()[0], self.rules)


if __name__ == "__main__":
    unittest.main()
