"""Incident policy, calendar exclusions, and persisted sensitivity evidence."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from copy import deepcopy
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from dotenv import load_dotenv
import psycopg

from modules.bronze_loading import connect_database
from modules.incident_awareness.analysis import (
    analyze_scenario, competition_ranks, load_policy,
)
from modules.incident_awareness import store as incident_store
from modules.trend_analytics.analysis import load_policy as load_trend_policy
from modules.trend_analytics.store import CONFIG as TREND_CONFIG


class IncidentAwarenessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(incident_store.CONFIG.read_text(encoding="utf-8"))
        cls.trend_config = json.loads(TREND_CONFIG.read_text(encoding="utf-8"))
        cls.incidents = load_policy(cls.config)[3]
        cls.policy = load_trend_policy(cls.trend_config, "overview")

    def test_exclusion_preserves_calendar_and_breaks_window(self):
        months = [date(2024, m, 1) for m in range(1, 13)]
        rows = analyze_scenario(months, [100] * 12, "PRINT_BOOK",
                                self.incidents, self.policy)
        self.assertEqual(rows[3]["excluded_checkouts"], 100)
        self.assertEqual(rows[0]["excluded_mom_status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(rows[0]["excluded_yoy_status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(rows[4]["raw_checkouts"], 100)
        self.assertEqual(rows[4]["context_ids"], ["spl_ransomware_2024"])
        self.assertIsNone(rows[4]["excluded_checkouts"])
        self.assertIsNone(rows[4]["excluded_rolling_3m_sum"])
        self.assertEqual(rows[4]["excluded_trend_label"], "MISSING")
        self.assertEqual(rows[7]["excluded_mom_status"], "MISSING_MONTH")
        self.assertIsNone(rows[7]["excluded_rolling_3m_sum"])
        self.assertEqual(rows[9]["excluded_rolling_3m_sum"], 300)
        self.assertEqual(rows[9]["excluded_growth_status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(rows[9]["excluded_anomaly_status"], "INSUFFICIENT_HISTORY")

    def test_zero_observed_remains_distinct_from_missing(self):
        months = [date(2024, m, 1) for m in range(1, 5)]
        rows = analyze_scenario(months, [0, 0, 5, 0], "EBOOK", (), self.policy)
        self.assertEqual(rows[2]["excluded_mom_status"], "NEW_ACTIVITY")
        self.assertIsNone(rows[2]["excluded_mom"])
        self.assertEqual(rows[2]["excluded_rolling_3m_sum"], 5)
        self.assertEqual(rows[3]["excluded_mom_status"], "OK")

    def test_incident_only_excludes_affected_formats(self):
        month = date(2024, 6, 1)
        for fmt in ("PRINT_BOOK", "EBOOK", "AUDIOBOOK", "COMIC"):
            with self.subTest(format=fmt):
                row, = analyze_scenario([month], [10], fmt, self.incidents, self.policy)
                affected = fmt in ("PRINT_BOOK", "EBOOK")
                self.assertEqual(row["context_ids"], ["spl_ransomware_2024"] if affected else [])
                self.assertEqual(row["excluded_checkouts"], None if affected else 10)

    def test_policy_rejects_untraceable_or_misaligned_incidents(self):
        for change in (
            {"source_urls": ["http://example.com"]},
            {"excluded_formats": ["AUDIOBOOK"]},
            {"event_date": "2024-08-01"},
            {"start_month": "2024-07", "end_month": "2024-05"},
        ):
            with self.subTest(change=change):
                bad = deepcopy(self.config)
                bad["incidents"][0].update(change)
                with self.assertRaises(ValueError):
                    load_policy(bad)

    def test_rank_ties_and_missing_candidates(self):
        ranks = competition_ranks({"a": 20, "b": 20, "c": None, "d": 10})
        self.assertEqual(ranks, {"a": 1, "b": 1, "c": None, "d": 3})

    def test_digest_detects_registry_and_comparison_changes(self):
        row = {"incident_id": "sample", "start_month": date(2024, 5, 1)}
        baseline = incident_store.result_digest([row], [], [], [])
        self.assertEqual(baseline, incident_store.result_digest([dict(row)], [], [], []))
        self.assertNotEqual(baseline, incident_store.result_digest([], [], [], [row]))


@unittest.skipUnless(os.environ.get("BOOKSCOPE_TEST_DB") == "1",
                     "set BOOKSCOPE_TEST_DB=1 for PostgreSQL integration")
class IncidentPostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_dotenv(incident_store.ROOT / ".env")
        cls.conn = connect_database()
        current = cls.conn.execute("""SELECT data_version,trend_rules_version,policy_version
            FROM ops.current_incident_run WHERE id=1""").fetchone()
        if not current:
            raise AssertionError("current incident publication required")
        cls.version, cls.trend, cls.policy = current[0].strip(), current[1], current[2]
        cls.incidents = load_policy(json.loads(incident_store.CONFIG.read_bytes()))[3]
        cls.overview = cls.conn.execute("""SELECT month_start,format_key,checkouts
            FROM gold.monthly_overview WHERE data_version=%s""", (cls.version,)).fetchall()
        cls.book_count = cls.conn.execute("""SELECT count(*) FROM gold.book_monthly_features
            WHERE data_version=%s""", (cls.version,)).fetchone()[0]

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_current_views_reconcile_and_replay(self):
        c = self.conn
        report = incident_store.validate(c, self.version, self.trend, self.policy)
        self.assertTrue(self.overview)
        self.assertGreater(self.book_count, 0)
        self.assertEqual((report["incident_count"], report["overview_count"],
                          report["book_count"], report["comparison_count"]),
                         (len(self.incidents), len(self.overview), self.book_count, len(self.overview)))
        self.assertEqual(c.execute("SELECT count(*) FROM ds.current_incident_books").fetchone()[0],
                         self.book_count)
        self.assertCountEqual(c.execute("""SELECT month_start,format_key,raw_checkouts
            FROM ds.current_incident_overview""").fetchall(), self.overview)
        self.assertCountEqual(c.execute("""SELECT month_start,format_key,raw_checkouts
            FROM ds.current_incident_comparisons""").fetchall(), self.overview)
        mismatches = c.execute("""SELECT count(*) FROM ds.current_incident_books i
            JOIN gold.book_monthly_features g USING(data_version,book_record_key,month_start)
            WHERE i.raw_checkouts IS DISTINCT FROM g.checkouts
              OR i.raw_rolling_3m_sum IS DISTINCT FROM g.rolling_3m_sum
              OR i.format_key IS DISTINCT FROM g.format_key""").fetchone()[0]
        self.assertEqual(mismatches, 0)
        self.assertEqual(incident_store.replay(c, version=self.version)["outcome"],
                         "REPRODUCED")
        self.assertEqual(incident_store.run(c)["outcome"], "REUSED")

    def test_legacy_result_digests_survive_additive_schema_change(self):
        c = self.conn
        historical = c.execute("""SELECT data_version,policy_version FROM ops.incident_runs
            WHERE status='SUCCEEDED' AND trend_rules_version=%s
              AND policy_version IN ('incident_v1_2026_12_09','incident_v2_2026_12_09')
            ORDER BY data_version,policy_version""", (self.trend,)).fetchall()
        if not historical:
            self.skipTest("no legacy incident policies for these trend rules")
        for version, policy in historical:
            with self.subTest(version=version, policy=policy):
                report = incident_store.validate(c, version, self.trend, policy)
                self.assertEqual(report["status"], "SUCCEEDED")

    def test_flagged_raw_and_excluded_policy_effect(self):
        c = self.conn
        month = date(2024, 5, 1)
        raw = incident_store.compare(c, month, "PRINT_BOOK", "RAW")
        flagged = incident_store.compare(c, month, "PRINT_BOOK", "FLAGGED")
        excluded = incident_store.compare(c, month, "PRINT_BOOK", "EXCLUDED")
        self.assertEqual(raw["checkouts"], flagged["checkouts"])
        self.assertEqual(raw["mom"], flagged["mom"])
        self.assertEqual(raw["mom_status"], "OK")
        self.assertEqual(raw["incident_ids"], [])
        self.assertEqual(flagged["incident_ids"], ["spl_ransomware_2024"])
        self.assertIsNone(excluded["checkouts"])
        self.assertIsNone(excluded["mom"])
        self.assertEqual(excluded["rank_status"], "NOT_COMPARABLE")
        self.assertEqual(excluded["ranked_books"], 0)
        august = incident_store.compare(c, date(2024, 8, 1), "PRINT_BOOK", "EXCLUDED")
        self.assertEqual(august["mom_status"], "MISSING_MONTH")
        self.assertIsNone(august["rolling_3m_sum"])
        groups = c.execute("""SELECT month_start,format_key,excluded,
                bool_and(excluded_checkouts IS NOT DISTINCT FROM
                         CASE WHEN NOT excluded THEN raw_checkouts END)
            FROM ds.current_incident_books GROUP BY month_start,format_key,excluded""")
        for month, fmt, excluded, values_match in groups:
            with self.subTest(month=month, format=fmt):
                expected = any(i.start_month <= month <= i.end_month and fmt in i.excluded_formats
                               for i in self.incidents)
                self.assertEqual(excluded, expected)
                self.assertTrue(values_match)
        self.assertEqual(c.execute("""SELECT count(*) FROM ds.current_incident_books
            WHERE month_start='2024-08-01' AND format_key='PRINT_BOOK'
              AND excluded_mom IS NOT NULL""").fetchone()[0], 0)

    def test_successful_results_are_immutable(self):
        c = self.conn
        key = (self.version, self.trend, self.policy)
        for query in (
            """UPDATE ds.incident_overview SET raw_checkouts=raw_checkouts+1
               WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s""",
            """DELETE FROM ops.data_incidents WHERE data_version=%s
               AND trend_rules_version=%s AND policy_version=%s""",
            """UPDATE ops.incident_runs SET error_text='changed' WHERE data_version=%s
               AND trend_rules_version=%s AND policy_version=%s""",
        ):
            with self.subTest(query=query.split()[0]):
                with self.assertRaises(psycopg.Error):
                    with c.transaction():
                        c.execute(query, key)
        self.assertEqual(incident_store.validate(c, *key)["overview_count"], len(self.overview))

    def test_sql_windows_and_ranks_reconcile_independently(self):
        c = self.conn
        windows = c.execute("""WITH w AS (
            SELECT book_record_key,month_start,excluded_checkouts,
              excluded_rolling_3m_sum,excluded_mom_status,excluded_yoy_status,
              count(excluded_checkouts) OVER last3 AS n3,
              sum(excluded_checkouts) OVER last3 AS s3,
              lag(excluded_checkouts,1) OVER series AS prev,
              lag(excluded_checkouts,12) OVER series AS year_ago,
              row_number() OVER series AS rn
            FROM ds.current_incident_books
            WINDOW last3 AS (PARTITION BY book_record_key ORDER BY month_start
                             ROWS BETWEEN 2 PRECEDING AND CURRENT ROW),
                   series AS (PARTITION BY book_record_key ORDER BY month_start)
        ) SELECT count(*) FILTER (WHERE excluded_rolling_3m_sum IS DISTINCT FROM
              CASE WHEN n3=3 THEN s3 END),
          count(*) FILTER (WHERE excluded_mom_status IS DISTINCT FROM CASE
              WHEN excluded_checkouts IS NULL THEN 'MISSING_MONTH'
              WHEN rn=1 THEN 'INSUFFICIENT_HISTORY'
              WHEN prev IS NULL THEN 'MISSING_MONTH'
              WHEN prev=0 AND excluded_checkouts>0 THEN 'NEW_ACTIVITY'
              WHEN prev=0 THEN 'NO_ACTIVITY' ELSE 'OK' END),
          count(*) FILTER (WHERE excluded_yoy_status IS DISTINCT FROM CASE
              WHEN excluded_checkouts IS NULL THEN 'MISSING_MONTH'
              WHEN rn<=12 THEN 'INSUFFICIENT_HISTORY'
              WHEN year_ago IS NULL THEN 'MISSING_MONTH'
              WHEN year_ago=0 AND excluded_checkouts>0 THEN 'NEW_ACTIVITY'
              WHEN year_ago=0 THEN 'NO_ACTIVITY' ELSE 'OK' END)
            FROM w""").fetchone()
        self.assertEqual(windows, (0, 0, 0))
        ranks = c.execute("""WITH base AS MATERIALIZED (
            SELECT month_start,format_key,raw_rolling_3m_sum,raw_rank,
              excluded_rolling_3m_sum,excluded_rank
            FROM ds.current_incident_books
        ), ranked AS (
            SELECT *,rank() OVER (PARTITION BY month_start,format_key
                        ORDER BY raw_rolling_3m_sum DESC NULLS LAST) AS expected_raw,
              rank() OVER (PARTITION BY month_start,format_key
                        ORDER BY excluded_rolling_3m_sum DESC NULLS LAST) AS expected_excluded
            FROM base
        ) SELECT count(*) FILTER (WHERE raw_rank IS DISTINCT FROM
              CASE WHEN raw_rolling_3m_sum IS NOT NULL THEN expected_raw END),
          count(*) FILTER (WHERE excluded_rank IS DISTINCT FROM
              CASE WHEN excluded_rolling_3m_sum IS NOT NULL THEN expected_excluded END)
          FROM ranked""").fetchone()
        self.assertEqual(ranks, (0, 0))

    def test_same_version_policy_change_and_unpublished_input_are_rejected(self):
        c = self.conn
        pointer = c.execute("""SELECT data_version,trend_rules_version,policy_version
            FROM ops.current_incident_run WHERE id=1""").fetchone()
        changed = deepcopy(json.loads(incident_store.CONFIG.read_text(encoding="utf-8")))
        changed["rank_top_n"] = changed["rank_top_n"] + 1
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "changed.json"
            path.write_text(json.dumps(changed), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "bump policy_version"):
                incident_store.run(c, config_path=path)
        with self.assertRaisesRegex(ValueError, "published Gold"):
            incident_store.run(c, version="0" * 64)
        self.assertEqual(c.execute("""SELECT data_version,trend_rules_version,policy_version
            FROM ops.current_incident_run WHERE id=1""").fetchone(), pointer)
        self.assertEqual(incident_store.validate(c, *pointer)["overview_count"], len(self.overview))

    def test_failed_run_cannot_be_current_and_truncate_is_blocked(self):
        c = self.conn
        hashes = c.execute("""SELECT gold_output_sha256,trend_result_sha256,
            config_sha256,code_sha256 FROM ops.incident_runs
            WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s""",
            (self.version, self.trend, self.policy)).fetchone()
        trial_policy = "incident_failed_" + uuid4().hex
        with self.assertRaises(psycopg.Error):
            with c.transaction():
                c.execute("""INSERT INTO ops.incident_runs
                    (data_version,trend_rules_version,policy_version,status,
                     gold_output_sha256,trend_result_sha256,config_sha256,code_sha256)
                    VALUES (%s,%s,%s,'FAILED',%s,%s,%s,%s)""",
                    (self.version, self.trend, trial_policy, *hashes))
                c.execute("UPDATE ops.current_incident_run SET policy_version=%s WHERE id=1",
                          (trial_policy,))
        with self.assertRaises(psycopg.Error):
            with c.transaction():
                c.execute("TRUNCATE ds.incident_books")
        self.assertEqual(incident_store.validate(c, self.version, self.trend,
                                                  self.policy)["book_count"], self.book_count)

    def test_failed_insert_rolls_back_and_keeps_pointer(self):
        c = self.conn
        trial = deepcopy(json.loads(incident_store.CONFIG.read_text(encoding="utf-8")))
        trial["policy_version"] = "incident_trial_" + uuid4().hex
        pointer = c.execute("""SELECT data_version,trend_rules_version,policy_version
            FROM ops.current_incident_run WHERE id=1""").fetchone()
        original = incident_store._insert_rows

        def inject(conn, table, columns, rows):
            if table == "ds.incident_books":
                raise RuntimeError("injected incident book failure")
            original(conn, table, columns, rows)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trial.json"
            path.write_text(json.dumps(trial), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "injected incident book failure"):
                with c.transaction():
                    with patch("modules.incident_awareness.store._insert_rows", side_effect=inject):
                        incident_store.run(c, config_path=path)
        self.assertEqual(c.execute("""SELECT data_version,trend_rules_version,policy_version
            FROM ops.current_incident_run WHERE id=1""").fetchone(), pointer)
        self.assertEqual(c.execute("""SELECT count(*) FROM ops.incident_runs
            WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s""",
            (self.version, self.trend, trial["policy_version"])).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
