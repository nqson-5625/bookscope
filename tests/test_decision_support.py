"""Evidence, reliability, ranking, and publication rules for decision scores."""

import json
import os
from copy import deepcopy
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from dotenv import load_dotenv
import psycopg

from modules.bronze_loading import connect_database
from modules.decision_support.analysis import load_policy, score_books
from modules.decision_support import store as decision_store


def fixture_books(months):
    books = {}
    for key, count in (("a", 10), ("b", 20)):
        books[key] = {"format_key": "EBOOK", "rows": [
            {"raw_checkouts": count,
             "excluded_checkouts": None if 5 <= month.month <= 7 and month.year == 2024
             else count,
             "incident_ids": ["fixture_incident"] if 5 <= month.month <= 7
             and month.year == 2024 else [],
             "excluded": 5 <= month.month <= 7 and month.year == 2024}
            for month in months]}
    return books


class DecisionSupportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(decision_store.CONFIG.read_text(encoding="utf-8"))
        cls.config["earliest_evaluation_month"] = "2024-06"
        cls.config["minimum_comparable_books"] = 2
        cls.policy = load_policy(cls.config)
        cls.months = ([date(2024, m, 1) for m in range(1, 13)]
                      + [date(2025, m, 1) for m in range(1, 4)])

    def test_components_and_score_use_same_month_peers(self):
        rows = score_books(self.months, fixture_books(self.months), self.policy)
        chosen = {(r["incident_mode"], r["book_record_key"], r["evaluation_month"]): r
                  for r in rows}
        raw_a = chosen[("RAW", "a", date(2024, 6, 1))]
        raw_b = chosen[("RAW", "b", date(2024, 6, 1))]
        self.assertEqual(raw_a["component_scores"], {"V": 0.0, "G": 0.5, "S": 1.0})
        self.assertEqual(raw_b["component_scores"], {"V": 1.0, "G": 0.5, "S": 1.0})
        self.assertEqual((raw_a["score"], raw_b["score"]), (42.5, 82.5))
        self.assertEqual((raw_a["rank"], raw_b["rank"]), (2, 1))
        self.assertEqual(raw_b["reliability_status"], "CONTEXT")
        self.assertIn("INCIDENT_CONTEXT", raw_b["limitation_codes"])
        self.assertEqual(raw_b["summary_metrics"]["comparison_books"], 2)
        for mode in ("FLAGGED", "EXCLUDED"):
            row = chosen[(mode, "b", date(2024, 6, 1))]
            self.assertIsNone(row["score"])
            self.assertEqual(row["reliability_status"], "INSUFFICIENT_RELIABLE_DATA")
        self.assertEqual(chosen[("EXCLUDED", "b", date(2024, 6, 1))]
                         ["excluded_months"], [date(2024, 5, 1), date(2024, 6, 1)])
        self.assertEqual(chosen[("FLAGGED", "b", date(2024, 6, 1))]
                         ["excluded_months"], [])

    def test_all_four_formats_rank_against_their_own_peers(self):
        formats = ("PRINT_BOOK", "EBOOK", "AUDIOBOOK", "COMIC")
        books = {f"{fmt}-{key}": dict(item, format_key=fmt)
                 for fmt in formats for key, item in fixture_books(self.months).items()}
        rows = score_books(self.months, books, self.policy)
        ranked = {r["book_record_key"]: (r["rank"], r["summary_metrics"]["comparison_books"])
                  for r in rows if r["incident_mode"] == "RAW"
                  and r["evaluation_month"] == self.policy.earliest_month}
        self.assertEqual(ranked, {f"{fmt}-{key}": (rank, 2)
                                  for fmt in formats for key, rank in (("a", 2), ("b", 1))})

    def test_incident_window_expires_and_future_values_do_not_leak(self):
        books = fixture_books(self.months)
        full = score_books(self.months, books, self.policy)
        prefix_months = self.months[:12]
        prefix = score_books(prefix_months,
                             {k: {"format_key": v["format_key"], "rows": v["rows"][:12]}
                              for k, v in books.items()}, self.policy)
        self.assertEqual(prefix, [r for r in full if r["evaluation_month"] <= date(2024, 12, 1)])
        for mode in ("FLAGGED", "EXCLUDED"):
            december = next(r for r in full if r["incident_mode"] == mode
                            and r["book_record_key"] == "b"
                            and r["evaluation_month"] == date(2024, 12, 1))
            january = next(r for r in full if r["incident_mode"] == mode
                           and r["book_record_key"] == "b"
                           and r["evaluation_month"] == date(2025, 1, 1))
            self.assertIsNone(december["score"])
            self.assertEqual(january["reliability_status"], "READY")
            self.assertEqual(january["score"], 82.5)

    def test_missing_and_zero_baseline_suppress_false_precision(self):
        books = fixture_books(self.months)
        books["z"] = {"format_key": "EBOOK", "rows": [
            {"raw_checkouts": 0 if i < 3 else 5, "excluded_checkouts": 0 if i < 3 else 5,
             "incident_ids": [], "excluded": False} for i in range(len(self.months))]}
        books["m"] = {"format_key": "EBOOK", "rows": [
            {"raw_checkouts": None if i == 2 else 5,
             "excluded_checkouts": None if i == 2 else 5,
             "incident_ids": [], "excluded": False} for i in range(len(self.months))]}
        rows = score_books(self.months, books, self.policy)
        zero = next(r for r in rows if r["incident_mode"] == "RAW"
                    and r["book_record_key"] == "z"
                    and r["evaluation_month"] == date(2024, 6, 1))
        missing = next(r for r in rows if r["incident_mode"] == "RAW"
                       and r["book_record_key"] == "m"
                       and r["evaluation_month"] == date(2024, 6, 1))
        self.assertEqual(zero["reliability_status"], "UNDEFINED_GROWTH")
        self.assertIsNone(zero["score"])
        self.assertIn("ZERO_BASELINE", zero["limitation_codes"])
        self.assertEqual(missing["reliability_status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(missing["evidence_window"]["observed_months"], 5)

    def test_ties_share_volume_component_and_small_peer_group_is_unscored(self):
        books = fixture_books(self.months)
        books["b"]["rows"] = deepcopy(books["a"]["rows"])
        rows = score_books(self.months, books, self.policy)
        tied = [r for r in rows if r["incident_mode"] == "RAW"
                and r["evaluation_month"] == date(2024, 6, 1)]
        self.assertEqual([r["component_scores"]["V"] for r in tied], [0.5, 0.5])
        self.assertEqual([r["rank"] for r in tied], [1, 1])
        strict = deepcopy(self.config)
        strict["minimum_comparable_books"] = 3
        unscored = [r for r in score_books(self.months, books, load_policy(strict))
                    if r["incident_mode"] == "RAW"
                    and r["evaluation_month"] == date(2024, 6, 1)]
        self.assertTrue(all(r["score"] is None and
                            r["reliability_status"] == "INSUFFICIENT_COMPARISON_SET"
                            for r in unscored))

    def test_invalid_weights_or_early_evaluation_are_rejected(self):
        bad = deepcopy(self.config)
        bad["weights"]["volume"] = "0.41"
        with self.assertRaises(ValueError):
            load_policy(bad)
        before_gate = deepcopy(self.config)
        before_gate["earliest_evaluation_month"] = "2023-11"
        with self.assertRaises(ValueError):
            decision_store._validate_policy_scope(load_policy(before_gate))


@unittest.skipUnless(os.environ.get("BOOKSCOPE_TEST_DB") == "1",
                     "set BOOKSCOPE_TEST_DB=1 for PostgreSQL integration")
class DecisionPostgresTests(unittest.TestCase):
    modes = ("RAW", "FLAGGED", "EXCLUDED")

    @classmethod
    def setUpClass(cls):
        load_dotenv(decision_store.ROOT / ".env")
        cls.conn = connect_database()
        row = cls.conn.execute("""SELECT data_version,trend_rules_version,
            incident_policy_version,score_version FROM ops.current_decision_run WHERE id=1""").fetchone()
        if row is None:
            raise AssertionError("current decision publication required")
        cls.identity = (row[0].strip(), row[1], row[2], row[3])
        cls.policy = load_policy(json.loads(decision_store.CONFIG.read_bytes()))
        cls.rows_per_mode = cls.conn.execute("""SELECT count(*) FROM gold.book_monthly_features
            WHERE data_version=%s AND month_start >= %s""",
            (cls.identity[0], cls.policy.earliest_month)).fetchone()[0]

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def test_current_result_replays_and_reuses_without_duplication(self):
        c = self.conn
        report = decision_store.validate(c, *self.identity)
        self.assertGreater(self.rows_per_mode, 0)
        self.assertEqual(report["score_count"], len(self.modes) * self.rows_per_mode)
        self.assertEqual(dict(c.execute("""SELECT incident_mode,count(*)
            FROM ds.current_decision_scores GROUP BY incident_mode""")),
            {mode: self.rows_per_mode for mode in self.modes})
        self.assertEqual(c.execute("SELECT count(*) FROM ds.current_flagged_decision_scores"
                                   ).fetchone()[0], self.rows_per_mode)
        self.assertEqual(decision_store.replay(c, version=self.identity[0])["outcome"],
                         "REPRODUCED")
        self.assertEqual(decision_store.run(c)["outcome"], "REUSED")

    def test_score_availability_matches_gold_and_incident_windows(self):
        # Gold growth requires six observations and a positive prior three-month sum.
        # Build the windows before applying the first evaluation month.
        available, mismatches = self.conn.execute("""WITH windows AS (
            SELECT g.book_record_key,g.month_start AS evaluation_month,g.format_key,
                   g.book_growth_3m IS NOT NULL AS has_growth,
                   bool_or(cardinality(i.incident_ids)>0) OVER history AS flagged,
                   bool_or(i.excluded) OVER history AS excluded
            FROM gold.book_monthly_features g
            JOIN ds.current_incident_books i USING(data_version,book_record_key,month_start)
            WHERE g.data_version=%s
            WINDOW history AS (PARTITION BY g.book_record_key ORDER BY g.month_start
                               ROWS BETWEEN 5 PRECEDING AND CURRENT ROW)
        ), candidates AS (
            SELECT book_record_key,evaluation_month,format_key,incident_mode,
                   has_growth AND NOT (incident_mode='FLAGGED' AND flagged
                                    OR incident_mode='EXCLUDED' AND excluded) AS eligible
            FROM windows CROSS JOIN unnest(%s::text[]) AS modes(incident_mode)
            WHERE evaluation_month >= %s
        ), expected AS (
            SELECT *, eligible AND count(*) FILTER (WHERE eligible) OVER
                (PARTITION BY evaluation_month,format_key,incident_mode) >= %s AS should_score
            FROM candidates
        )
        SELECT count(*) FILTER (WHERE should_score),
               count(*) FILTER (WHERE s.book_record_key IS NULL
                                OR should_score IS DISTINCT FROM (s.score IS NOT NULL))
        FROM expected FULL JOIN ds.current_decision_scores s
            USING(book_record_key,evaluation_month,format_key,incident_mode)""",
            (self.identity[0], list(self.modes), self.policy.earliest_month,
             self.policy.minimum_comparable_books)).fetchone()
        self.assertEqual(mismatches, 0)
        self.assertEqual(decision_store.validate(self.conn, *self.identity)["available_count"],
                         available)

    def test_incident_modes_and_explanations_on_real_data(self):
        c = self.conn
        key = c.execute("""SELECT book_record_key FROM ds.current_decision_scores
            WHERE evaluation_month='2024-05-01' AND incident_mode='RAW'
              AND format_key='PRINT_BOOK' AND score IS NOT NULL
            ORDER BY score DESC,book_record_key LIMIT 1""").fetchone()[0].strip()
        may = decision_store.compare(c, key, date(2024, 5, 1))
        self.assertIsNotNone(may["RAW"]["score"])
        self.assertEqual(may["RAW"]["reliability_status"], "CONTEXT")
        for mode in ("FLAGGED", "EXCLUDED"):
            self.assertIsNone(may[mode]["score"])
            self.assertEqual(may[mode]["reliability_status"],
                             "INSUFFICIENT_RELIABLE_DATA")
        self.assertEqual(may["RAW"]["scope_id"], "SELECTED_DETAIL")
        self.assertEqual(may["RAW"]["evidence_window"]["end_month"], "2024-05-01")
        self.assertEqual(decision_store.top(c, date(2024, 5, 1), "PRINT_BOOK",
                                            "FLAGGED", 20), [])
        self.assertTrue(decision_store.top(c, date(2025, 12, 1), "EBOOK", "FLAGGED", 3))

    def test_sql_score_formula_rank_and_evaluation_gate(self):
        c = self.conn
        row = c.execute("""SELECT count(*) FILTER (WHERE evaluation_month<%s),
            count(*) FILTER (WHERE score IS NOT NULL AND
              (component_scores IS NULL OR rank IS NULL OR
               reliability_status NOT IN ('READY','CONTEXT'))),
            count(*) FILTER (WHERE score IS NULL AND
              (component_scores IS NOT NULL OR rank IS NOT NULL)),
            count(*) FILTER (WHERE score IS NOT NULL AND abs(score-
              100*(%s*(component_scores->>'V')::numeric+
                   %s*(component_scores->>'G')::numeric+
                   %s*(component_scores->>'S')::numeric))>0.005001)
            FROM ds.current_decision_scores""",
            (self.policy.earliest_month, self.policy.volume_weight,
             self.policy.growth_weight, self.policy.stability_weight)).fetchone()
        self.assertEqual(row, (0, 0, 0, 0))
        ranks = c.execute("""WITH base AS MATERIALIZED (
            SELECT incident_mode,evaluation_month,format_key,score,rank
            FROM ds.current_decision_scores
        ), expected AS (
            SELECT *,rank() OVER (PARTITION BY incident_mode,evaluation_month,format_key
              ORDER BY score DESC NULLS LAST) AS computed FROM base
        ) SELECT count(*) FROM expected WHERE rank IS DISTINCT FROM
            CASE WHEN score IS NOT NULL THEN computed END""").fetchone()[0]
        self.assertEqual(ranks, 0)

    def test_summary_windows_reconcile_to_incident_facts(self):
        c = self.conn
        mismatches = c.execute("""WITH windows AS (
            SELECT book_record_key,month_start,
              count(raw_checkouts) OVER prior AS raw_prior_n,
              sum(raw_checkouts) OVER prior AS raw_prior,
              count(raw_checkouts) OVER recent AS raw_recent_n,
              sum(raw_checkouts) OVER recent AS raw_recent,
              count(excluded_checkouts) OVER prior AS excluded_prior_n,
              sum(excluded_checkouts) OVER prior AS excluded_prior,
              count(excluded_checkouts) OVER recent AS excluded_recent_n,
              sum(excluded_checkouts) OVER recent AS excluded_recent
            FROM ds.incident_books
            WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s
            WINDOW prior AS (PARTITION BY book_record_key ORDER BY month_start
                             ROWS BETWEEN 5 PRECEDING AND 3 PRECEDING),
                   recent AS (PARTITION BY book_record_key ORDER BY month_start
                              ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
        ), scores AS (
            SELECT book_record_key,evaluation_month,incident_mode,summary_metrics
            FROM ds.decision_scores
            WHERE data_version=%s AND trend_rules_version=%s
              AND incident_policy_version=%s AND score_version=%s
        ) SELECT count(*) FROM scores s
          JOIN windows w ON w.book_record_key=s.book_record_key
            AND w.month_start=s.evaluation_month
          WHERE (s.summary_metrics->>'previous_3m_checkouts')::bigint
            IS DISTINCT FROM CASE
              WHEN s.incident_mode='EXCLUDED' AND w.excluded_prior_n=3
                AND w.excluded_recent_n=3 THEN w.excluded_prior
              WHEN s.incident_mode<>'EXCLUDED' AND w.raw_prior_n=3
                AND w.raw_recent_n=3 THEN w.raw_prior END
             OR (s.summary_metrics->>'recent_3m_checkouts')::bigint
            IS DISTINCT FROM CASE
              WHEN s.incident_mode='EXCLUDED' AND w.excluded_prior_n=3
                AND w.excluded_recent_n=3 THEN w.excluded_recent
              WHEN s.incident_mode<>'EXCLUDED' AND w.raw_prior_n=3
                AND w.raw_recent_n=3 THEN w.raw_recent END""",
            (*self.identity[:3], *self.identity)).fetchone()[0]
        self.assertEqual(mismatches, 0)

    def test_successful_rows_and_pointer_are_protected(self):
        c = self.conn
        with self.assertRaises(psycopg.Error):
            with c.transaction():
                c.execute("""UPDATE ds.decision_scores SET score=score
                    WHERE data_version=%s AND trend_rules_version=%s
                      AND incident_policy_version=%s AND score_version=%s""",
                          self.identity)
        with self.assertRaises(psycopg.Error):
            with c.transaction():
                c.execute("TRUNCATE ds.decision_scores")
        with self.assertRaises(psycopg.Error):
            with c.transaction():
                c.execute("""UPDATE ops.decision_runs SET error_text='changed'
                    WHERE data_version=%s AND trend_rules_version=%s
                      AND incident_policy_version=%s AND score_version=%s""",
                          self.identity)
        hashes = c.execute("""SELECT gold_output_sha256,trend_result_sha256,
            incident_result_sha256,config_sha256,code_sha256 FROM ops.decision_runs
            WHERE data_version=%s AND trend_rules_version=%s
              AND incident_policy_version=%s AND score_version=%s""",
            self.identity).fetchone()
        trial = "decision_failed_" + uuid4().hex
        with self.assertRaises(psycopg.Error):
            with c.transaction():
                c.execute("""INSERT INTO ops.decision_runs
                    (data_version,trend_rules_version,incident_policy_version,
                     score_version,status,gold_output_sha256,trend_result_sha256,
                     incident_result_sha256,config_sha256,code_sha256)
                    VALUES (%s,%s,%s,%s,'FAILED',%s,%s,%s,%s,%s)""",
                    (*self.identity[:3], trial, *hashes))
                c.execute("UPDATE ops.current_decision_run SET score_version=%s WHERE id=1",
                          (trial,))
        self.assertEqual(decision_store.validate(c, *self.identity)["score_count"],
                         len(self.modes) * self.rows_per_mode)

    def test_changed_policy_same_version_and_partial_insert_are_rejected(self):
        c = self.conn
        trial = deepcopy(json.loads(decision_store.CONFIG.read_text(encoding="utf-8")))
        trial["top_k"] += 1
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "changed.json"
            path.write_text(json.dumps(trial), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "bump score_version"):
                decision_store.run(c, config_path=path)
        trial["score_version"] = "decision_trial_" + uuid4().hex
        pointer = c.execute("""SELECT data_version,trend_rules_version,
            incident_policy_version,score_version FROM ops.current_decision_run
            WHERE id=1""").fetchone()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trial.json"
            path.write_text(json.dumps(trial), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "injected decision insert failure"):
                with c.transaction():
                    with patch("modules.decision_support.store._insert_rows",
                               side_effect=RuntimeError("injected decision insert failure")):
                        decision_store.run(c, config_path=path)
        self.assertEqual(c.execute("""SELECT data_version,trend_rules_version,
            incident_policy_version,score_version FROM ops.current_decision_run
            WHERE id=1""").fetchone(), pointer)
        self.assertEqual(c.execute("""SELECT count(*) FROM ops.decision_runs
            WHERE score_version=%s""", (trial["score_version"],)).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
