"""Historical evaluation semantics and PostgreSQL publication boundaries."""

from copy import deepcopy
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from dotenv import load_dotenv
import psycopg

from modules.analytics_evaluation import store
from modules.analytics_evaluation.analysis import evaluate, load_policy, outcome, trend_sensitivity
from modules.bronze_loading import connect_database
from modules.decision_support import store as decision_store
from modules.gold_analytics_marts.gate import read_pin
from modules.gold_analytics_marts.publish import publish
from modules.trend_analytics.analysis import SeriesPolicy


def evidence(value: int | None, incident: bool = False) -> dict:
    return {"raw_checkouts": value, "excluded_checkouts": None if incident else value,
            "incident_ids": ["fixture"] if incident else [], "excluded": incident}


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(store.CONFIG.read_text(encoding="utf-8"))
        self.config["top_k"] = 1
        self.policy = load_policy(self.config)
        self.months = [date(2023, month, 1) for month in range(1, 10)]
        self.earliest = self.months[5]
        self.books = {
            key: {"format_key": "EBOOK", "rows": [evidence(10)] * 9}
            for key in "abcd"
        }
        self.books["b"]["rows"][-1] = evidence(None)
        self.books["c"]["rows"][-3:] = [evidence(0)] * 3
        self.scores = [
            {"book_record_key": key, "evaluation_month": month, "scope_id": "SELECTED_DETAIL",
             "format_key": "EBOOK", "incident_mode": mode, "score": Decimal(score),
             "component_scores": {"V": v, "G": g, "S": s},
             "summary_metrics": {"recent_3m_checkouts": volume, "growth_3m": growth},
             "reliability_status": "READY"}
            for month in self.months[5:]
            for mode in ("RAW", "FLAGGED", "EXCLUDED")
            for key, score, v, g, s, volume, growth in (
                ("a", "80", 0.80, 0.60, 1.0, 30, 0.20),
                ("b", "70", 1.0, 0.50, 0.50, 50, 0.0),
                ("c", "60", 0.50, 1.0, 0.20, 25, 2.0),
                ("d", "80", 0.50, 0.70, 1.0, 28, 0.40),
            )
        ]

    def test_same_candidate_pool_and_strict_paired_comparison(self):
        report = evaluate(self.months, self.scores, self.books, self.earliest, self.policy)
        june = next(row for row in report["folds"] if row["mode"] == "FLAGGED")
        self.assertEqual(june["historical_candidates"], 4)
        methods = june["methods"]
        self.assertEqual(methods["COMPOSITE"]["top_book_record_keys"], ["a"])
        self.assertEqual(methods["VOLUME"]["top_book_record_keys"], ["b"])
        self.assertEqual(methods["GROWTH"]["top_book_record_keys"], ["c"])
        self.assertEqual(methods["COMPOSITE"]["precision_at_k"], 1)
        self.assertEqual(methods["GROWTH"]["precision_at_k"], 0)
        self.assertIsNone(methods["VOLUME"]["precision_at_k"])
        self.assertEqual(methods["VOLUME"]["precision_at_k_bounds"], [0, 1])
        self.assertEqual(methods["VOLUME"]["unlabeled_reasons"], {"FUTURE_MISSING": 1})
        self.assertIsNone(june["comparisons"]["VOLUME"]["hit_delta"])
        self.assertEqual(june["comparisons"]["GROWTH"]["hit_delta"], 1)
        self.assertEqual(report["by_mode"]["FLAGGED"]["paired"]["GROWTH"]["wins"], 1)
        self.assertEqual(report["by_mode"]["FLAGGED"]["fold_status_counts"],
                         {"EVALUATED": 1, "NO_FUTURE_WINDOW": 3})

    def test_future_only_changes_outcome(self):
        before = evaluate(self.months, self.scores, self.books, self.earliest, self.policy)
        books = deepcopy(self.books)
        books["a"]["rows"][6:] = [evidence(0)] * 3
        books["b"]["rows"][6:] = [evidence(999)] * 3
        after = evaluate(self.months, self.scores, books, self.earliest, self.policy)
        self.assertEqual(before["weight_sensitivity"], after["weight_sensitivity"])
        self.assertEqual(before["incident_sensitivity"], after["incident_sensitivity"])
        for old, new in zip(before["folds"], after["folds"]):
            for method, metrics in old["methods"].items():
                self.assertEqual(metrics["top_book_record_keys"],
                                 new["methods"][method]["top_book_record_keys"])
        self.assertEqual(before["folds"][0]["methods"]["COMPOSITE"]["precision_at_k"], 1)
        self.assertEqual(after["folds"][0]["methods"]["COMPOSITE"]["precision_at_k"], 0)

    def test_future_incident_gates_and_zero(self):
        window = [evidence(5, True), evidence(8), evidence(10)]
        self.assertEqual(outcome(window, "RAW", 20, Decimal(1)), ("LABELED", True, True))
        for mode in ("FLAGGED", "EXCLUDED"):
            self.assertEqual(outcome(window, mode, 20, Decimal(1)),
                             ("FUTURE_INCIDENT", None, True))
        self.assertEqual(outcome([evidence(0)] * 3, "FLAGGED", 0, Decimal(1)),
                         ("LABELED", False, False))
        self.assertEqual(outcome(window[:2], "RAW", 20, Decimal(1)),
                         ("NO_FUTURE_WINDOW", None, False))

    def test_partial_pool_and_precohort_rows(self):
        self.config["top_k"] = 5
        report = evaluate(self.months, self.scores, self.books, self.earliest,
                          load_policy(self.config))
        june = report["folds"][0]
        self.assertEqual(june["status"], "INSUFFICIENT_CANDIDATES")
        self.assertIsNone(june["methods"]["COMPOSITE"]["precision_at_k"])
        self.assertIsNone(june["methods"]["COMPOSITE"]["precision_at_k_bounds"])
        self.scores[0]["evaluation_month"] = self.months[4]
        with self.assertRaisesRegex(ValueError, "calendar or cohort"):
            evaluate(self.months, self.scores, self.books, self.earliest, self.policy)

    def test_folds_include_unscored_formats_but_not_absent_formats(self):
        self.books["d"]["format_key"] = "AUDIOBOOK"
        for row in self.scores:
            if row["book_record_key"] == "d":
                row.update(format_key="AUDIOBOOK", score=None, component_scores=None,
                           reliability_status="INSUFFICIENT_HISTORY")
        report = evaluate(self.months, self.scores, self.books, self.earliest, self.policy)
        self.assertCountEqual(
            [(r["evaluation_month"], r["format_key"], r["mode"], r["historical_candidates"])
             for r in report["folds"]],
            [(month.isoformat(), fmt, mode, candidates)
             for month in self.months[5:] for fmt, candidates in (("EBOOK", 3), ("AUDIOBOOK", 0))
             for mode in ("RAW", "FLAGGED", "EXCLUDED")])

    def test_weight_and_trend_sensitivity(self):
        report = evaluate(self.months, self.scores, self.books, self.earliest, self.policy)
        growth = next(row for row in report["weight_sensitivity"]
                      if row["scenario"] == "GROWTH_HEAVY")
        self.assertEqual(growth["jaccard_top_k"], 0)
        self.assertGreater(growth["rank_change_rate"], 0)
        trend_policy = SeriesPolicy(6, 12, Decimal(3), Decimal("0.10"), 1, 0, 1)
        book = {"a": {"format_key": "EBOOK",
                      "rows": [evidence(v) for v in (10, 10, 10, 10, 11, 11, 11, 11, 11)]}}
        trends = trend_sensitivity(self.months, book, self.earliest,
                                   trend_policy, self.policy.trend_thresholds)
        june = {row["scenario"]: row for row in trends
                if row["evaluation_month"] == "2023-06-01" and row["mode"] == "RAW"}
        self.assertEqual(june["PUBLISHED_THRESHOLD"]["rising"], 0)
        self.assertEqual(june["LOWER"]["alert_delta"], 1)


@unittest.skipUnless(os.environ.get("BOOKSCOPE_TEST_DB") == "1",
                     "set BOOKSCOPE_TEST_DB=1 for PostgreSQL integration")
class EvaluationPostgresTests(unittest.TestCase):
    def setUp(self):
        load_dotenv(store.ROOT / ".env")
        self.conn = connect_database()
        self.addCleanup(self.conn.close)
        self.source = store.current_decision(self.conn)
        self.assertIsNotNone(self.source)

    def test_live_report_validates_and_cannot_be_edited(self):
        status = store.execute(self.conn, action="status")
        self.assertEqual(status["status"], "SUCCEEDED")
        result = store.execute(self.conn, action="validate")
        self.assertEqual(result["report_sha256"], status["report_sha256"])
        report = store.execute(self.conn, action="show")
        groups = self.conn.execute("""SELECT evaluation_month,format_key,incident_mode,
                count(*),count(score) FROM ds.decision_scores
            WHERE data_version=%s AND trend_rules_version=%s
              AND incident_policy_version=%s AND score_version=%s
            GROUP BY evaluation_month,format_key,incident_mode""", self.source).fetchall()
        self.assertTrue(groups)
        self.assertEqual(report["decision_rows"], sum(total for _, _, _, total, _ in groups))
        self.assertCountEqual(
            [(r["evaluation_month"], r["format_key"], r["mode"], r["historical_candidates"])
             for r in report["folds"]],
            [(month.isoformat(), fmt, mode, scored) for month, fmt, mode, _, scored in groups])
        scenarios = {"PUBLISHED_THRESHOLD", *json.loads(store.CONFIG.read_bytes())["trend_thresholds"]}
        self.assertCountEqual(
            [(r["evaluation_month"], r["format_key"], r["mode"], r["scenario"])
             for r in report["trend_sensitivity"]],
            [(month.isoformat(), fmt, mode, scenario)
             for month, fmt, mode, _, _ in groups for scenario in scenarios])
        for row in report["folds"]:
            methods = row["methods"].values()
            self.assertTrue(all(metric["selected"] <= report["top_k"] for metric in methods))
        with self.assertRaisesRegex(psycopg.Error, "immutable"):
            with self.conn.transaction():
                self.conn.execute("""UPDATE ds.evaluation_reports SET report=report
                    WHERE data_version=%s AND trend_rules_version=%s AND incident_policy_version=%s
                      AND score_version=%s AND evaluation_version=%s""",
                    (*self.source, status["evaluation_version"]))

    def test_labeled_blocked_dq_fixture_prevents_gold_and_decision_publish(self):
        conn = self.conn
        pin = read_pin(conn)
        previous_gold = conn.execute("SELECT data_version FROM ops.current_publication").fetchone()[0]
        version = uuid4().hex * 2
        with conn.transaction(force_rollback=True):
            blocked = uuid4()
            conn.execute("""INSERT INTO ops.dq_runs
                (run_id,started_at,finished_at,status,contract_version,mapping_version,
                 selection_sha256,result_count,block_count,warning_count,
                 dq_version,code_sha256,config_sha256,source_state)
                SELECT %s,now(),greatest(clock_timestamp(),finished_at + interval '1 second'),
                       'BLOCK',contract_version,mapping_version,selection_sha256,
                       result_count+1,1,warning_count,dq_version,code_sha256,config_sha256,source_state
                FROM ops.dq_runs WHERE run_id=%s""", (blocked, pin.dq_run_id))
            conn.execute("""INSERT INTO ops.dq_results
                (run_id,result_no,metric_code,severity,status,stream,month_start,
                 snapshot_id,format_key,expected_value,observed_value,details)
                SELECT %s,result_no,metric_code,severity,status,stream,month_start,
                       snapshot_id,format_key,expected_value,observed_value,details
                FROM ops.dq_results WHERE run_id=%s""", (blocked, pin.dq_run_id))
            conn.execute("""INSERT INTO ops.dq_results
                (run_id,result_no,metric_code,severity,status,details)
                SELECT %s,max(result_no)+1,'SILVER_REJECTED_ROWS','BLOCK','BLOCK',
                       '{"fixture": "INVALID_CHECKOUTS"}'::jsonb
                FROM ops.dq_results WHERE run_id=%s""", (blocked, blocked))
            expected = pin.period.expected_count
            self.assertEqual(conn.execute("""SELECT status,expected_period_scopes,matched_period_scopes
                FROM ops.dq_gate WHERE run_id=%s""", (blocked,)).fetchone(),
                ("BLOCK", expected, expected))
            with self.assertRaisesRegex(ValueError, "DQ gate"):
                publish(conn, pin, "evaluation_fixture", version, "f" * 64, "f" * 64)
            with self.assertRaisesRegex(ValueError, "matching published Gold"):
                decision_store.run(conn, version=version)
            self.assertEqual(conn.execute("SELECT data_version FROM ops.current_publication"
                                          ).fetchone()[0], previous_gold)
            self.assertEqual(store.current_decision(conn), self.source)
            self.assertEqual(conn.execute("SELECT count(*) FROM ops.decision_runs WHERE data_version=%s",
                                          (version,)).fetchone()[0], 0)

    def test_reusing_evaluation_version_with_changed_config_is_rejected(self):
        with TemporaryDirectory() as directory:
            changed = Path(directory) / "evaluation.json"
            config = json.loads(store.CONFIG.read_text(encoding="utf-8"))
            config["top_k"] += 1
            changed.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "bump evaluation_version"):
                store.execute(self.conn, action="run", config=changed)


if __name__ == "__main__":
    unittest.main()
