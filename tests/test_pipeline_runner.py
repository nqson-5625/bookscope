import subprocess
import unittest
from unittest.mock import MagicMock, Mock, patch

from modules.pipeline_runner.__main__ import replay
from modules.pipeline_runner.registry import STEP_NAMES, selected_steps
from modules.pipeline_runner.runner import (PipelineRunner, StepFailure,
    acquire_refresh_locks, refresh_lock_keys, release_refresh_locks)


class PipelineRegistryTests(unittest.TestCase):
    def test_dependency_order_is_canonical(self):
        self.assertEqual(STEP_NAMES, ("ingestion", "raw_snapshot", "bronze", "silver",
                                      "data_quality", "gold", "publish"))
        self.assertEqual(selected_steps(from_step="gold"), ["gold", "publish"])
        self.assertEqual(selected_steps(only_step="bronze"), ["bronze"])

    def test_unknown_step_rejected(self):
        with self.assertRaises(ValueError):
            selected_steps(from_step="ds")
        with self.assertRaisesRegex(ValueError, "mutually exclusive"):
            selected_steps(from_step="gold", only_step="publish")

    def test_only_step_requires_successful_dependencies_in_same_run(self):
        runner = PipelineRunner(start="2023-01", end="2023-01", only_step="gold")
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ("FAILED",)
        with self.assertRaisesRegex(ValueError, "requires SUCCEEDED dependency data_quality"):
            runner._ensure_dependencies(conn, "gold")


class PipelineRetryTests(unittest.TestCase):
    def setUp(self):
        self.runner = PipelineRunner(start="2023-01", end="2023-01")

    @patch("modules.pipeline_runner.runner.subprocess.run")
    def test_ingestion_retry_is_bounded_and_reports_attempts(self, run):
        run.side_effect = [
            subprocess.CompletedProcess([], 1, "", "temporary network failure"),
            subprocess.CompletedProcess([], 0, '{"status":"COMPLETE"}\n', ""),
        ]
        with patch("modules.pipeline_runner.runner.time.sleep"):
            result = self.runner._run_process("ingestion", ["python", "fake"], retries=1)
        self.assertEqual(result["attempts"], 2)
        self.assertEqual(result["records"][0]["status"], "COMPLETE")
        self.assertEqual(run.call_count, 2)

    def test_gold_requires_a_single_published_version_report(self):
        with patch.object(self.runner, "_run_process", return_value={"records": []}):
            with self.assertRaisesRegex(ValueError, "did not report"):
                self.runner._execute("gold")
        report = {"records": [{"data_version": "a" * 64, "outcome": "REUSED"}]}
        with patch.object(self.runner, "_run_process", return_value=report):
            self.assertEqual(self.runner._execute("gold")["data_version"], "a" * 64)

    def test_publish_checks_version_from_same_run(self):
        conn = Mock()
        conn.execute.return_value.fetchone.return_value = ({"data_version": "a" * 64},)
        with patch("modules.pipeline_runner.recovery.validate_publication",
                   return_value={"current": False}) as validate:
            with self.assertRaisesRegex(ValueError, "not the current publication"):
                self.runner._publish(conn)
        validate.assert_called_once_with(conn, "a" * 64)

    def test_refresh_scope_is_checked_before_database_access(self):
        outside = PipelineRunner(start="2022-12", end="2023-01")
        with patch("modules.pipeline_runner.runner.connect_database") as connect:
            with self.assertRaisesRegex(ValueError, "outside configured range"):
                outside.run()
        connect.assert_not_called()

    @patch("modules.pipeline_runner.runner.subprocess.run")
    def test_retry_limit_returns_failure(self, run):
        run.return_value = subprocess.CompletedProcess([], 1, "", "API timeout")
        with patch("modules.pipeline_runner.runner.time.sleep"):
            with self.assertRaises(StepFailure):
                self.runner._run_process("ingestion", ["python", "fake"], retries=1)
        self.assertEqual(run.call_count, 2)


class PipelineLockTests(unittest.TestCase):
    def test_lock_scope_is_stable_and_distinguishes_ranges(self):
        first = refresh_lock_keys("2023-01", "2023-12", "both")
        same_month_subset = refresh_lock_keys("2023-06", "2024-02", "overview")
        other = refresh_lock_keys("2024-01", "2024-12", "both")
        self.assertIn("bookscope-refresh:2023-06", first)
        self.assertIn("bookscope-refresh:2023-06", same_month_subset)
        self.assertNotEqual(first[0], other[0])

    def test_lock_acquire_result_and_release_use_session_advisory_lock(self):
        conn = Mock()
        conn.execute.return_value.fetchone.side_effect = [(True,), (False,)]
        self.assertFalse(acquire_refresh_locks(conn, ["month-1", "month-2"]))
        self.assertIn("pg_advisory_unlock", conn.execute.call_args.args[0])
        conn.reset_mock()
        conn.execute.return_value.fetchone.side_effect = [(True,), (True,)]
        self.assertTrue(acquire_refresh_locks(conn, ["month-1", "month-2"]))
        release_refresh_locks(conn, ["month-1", "month-2"])
        self.assertIn("pg_advisory_unlock", conn.execute.call_args.args[0])


class PipelineRunTests(unittest.TestCase):
    def test_replay_requires_the_same_current_version(self):
        version = "a" * 64
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = (version,)
        database = MagicMock()
        database.__enter__.return_value = conn
        validation = {"current": True, "output_sha256": "b" * 64}
        process = {"records": [{"outcome": "REUSED", "data_version": version}]}
        with patch("modules.pipeline_runner.__main__.connect_database", return_value=database), \
             patch("modules.pipeline_runner.__main__.validate_publication", return_value=validation), \
             patch("modules.pipeline_runner.runner.PipelineRunner._run_process", return_value=process):
            self.assertEqual(replay(None)["status"], "REPLAYED")
        process["records"][0]["data_version"] = "c" * 64
        with patch("modules.pipeline_runner.__main__.connect_database", return_value=database), \
             patch("modules.pipeline_runner.__main__.validate_publication", return_value=validation), \
             patch("modules.pipeline_runner.runner.PipelineRunner._run_process", return_value=process):
            with self.assertRaisesRegex(ValueError, "did not reproduce"):
                replay(None)

    def test_failed_step_and_run_are_persisted(self):
        runner = PipelineRunner(start="2023-01", end="2023-01")
        conn = MagicMock()
        def execute(query, params=None):
            result = Mock()
            if "pg_try_advisory_lock" in query:
                result.fetchone.return_value = (True,)
            elif "SELECT operation,status" in query or "SELECT status FROM ops.pipeline_run_steps" in query:
                result.fetchone.return_value = None
            return result
        conn.execute.side_effect = execute
        database = MagicMock()
        database.__enter__.return_value = conn
        with patch("modules.pipeline_runner.runner.connect_database", return_value=database), \
             patch.object(runner, "_execute", side_effect=RuntimeError("ingestion broke")):
            with self.assertRaisesRegex(RuntimeError, "ingestion broke"):
                runner.run()
        statements = [call.args[0] for call in conn.execute.call_args_list]
        self.assertTrue(any("pipeline_run_steps SET status='FAILED'" in sql for sql in statements))
        self.assertTrue(any("pipeline_runs SET status='FAILED'" in sql for sql in statements))
        self.assertTrue(any("pg_advisory_unlock" in sql for sql in statements))

    def test_rejected_resume_does_not_change_completed_run(self):
        runner = PipelineRunner(start="2023-01", end="2023-01", run_id="f73f6584-1be4-43bc-bf30-c013ca213211")
        conn = MagicMock()
        def execute(query, params=None):
            result = Mock()
            if "pg_try_advisory_lock" in query:
                result.fetchone.return_value = (True,)
            elif "SELECT operation,status" in query:
                result.fetchone.return_value = ("REFRESH", "PUBLISHED", {}, "x")
            return result
        conn.execute.side_effect = execute
        database = MagicMock()
        database.__enter__.return_value = conn
        with patch("modules.pipeline_runner.runner.connect_database", return_value=database):
            with self.assertRaisesRegex(ValueError, "only resume"):
                runner.run()
        statements = [call.args[0] for call in conn.execute.call_args_list]
        self.assertFalse(any("UPDATE ops.pipeline_runs" in sql for sql in statements))


if __name__ == "__main__":
    unittest.main()
