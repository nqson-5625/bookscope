"""Execute pipeline steps, persist timings, and preserve failure provenance."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from uuid import UUID, uuid4

from modules.bronze_loading import connect_database
from modules.raw_snapshot import latest_complete_snapshot
from modules.source_ingestion.selection import iter_periods

from .logging import emit
from .registry import STEPS, selected_steps

ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "sql/pipeline_runner/001_pipeline_runs.sql"
ERROR_LIMIT = 4000


class StepFailure(RuntimeError):
    def __init__(self, step: str, returncode: int, detail: str):
        super().__init__(f"{step} failed (exit {returncode}): {detail[-ERROR_LIMIT:]}")
        self.step = step
        self.returncode = returncode


def refresh_lock_keys(start: str, end: str, stream: str) -> list[str]:
    return [f"bookscope-refresh:{month}" for month in iter_periods(start, end)]


def acquire_refresh_locks(conn, keys: list[str]) -> bool:
    acquired = []
    for key in keys:
        if not conn.execute("SELECT pg_try_advisory_lock(hashtextextended(%s,0))",
                            (key,)).fetchone()[0]:
            release_refresh_locks(conn, acquired)
            return False
        acquired.append(key)
    return True


def release_refresh_locks(conn, keys: list[str]) -> None:
    for key in reversed(keys):
        conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (key,))


class PipelineRunner:
    def __init__(self, *, start: str, end: str, stream: str = "both",
                 raw_root: Path | None = None, run_id: str | None = None,
                 from_step: str | None = None, only_step: str | None = None):
        self.start, self.end, self.stream = start, end, stream
        self.raw_root = raw_root or ROOT / "data/raw/seattle_checkouts"
        self.run_id = str(UUID(run_id)) if run_id else str(uuid4())
        self.requested = selected_steps(from_step=from_step, only_step=only_step)
        self.resuming = run_id is not None
        self.partial_selection = from_step is not None or only_step is not None
        self.config = ROOT / "configs/project_foundation.json"
        self.ingestion_config = ROOT / "configs/source_ingestion.json"
        self.steps = {step.name: step for step in STEPS}

    def _python(self, module: str, *args: str) -> list[str]:
        return [sys.executable, "-m", f"modules.{module}", *args]

    def _run_process(self, step: str, command: list[str], *, retries: int = 0) -> dict:
        env = os.environ.copy()
        src = str(ROOT / "src")
        env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        attempts = 0
        while True:
            attempts += 1
            completed = subprocess.run(command, cwd=ROOT, env=env, text=True,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       check=False)
            if completed.returncode == 0:
                records = []
                for line in completed.stdout.splitlines():
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        records.append({"message": line})
                return {"attempts": attempts, "records": records,
                        "stdout_tail": completed.stdout[-ERROR_LIMIT:]}
            reason = (completed.stderr or completed.stdout or "command failed")[-ERROR_LIMIT:]
            emit({"event": "step_attempt_failed", "run_id": self.run_id,
                  "step": step, "attempt": attempts,
                  "returncode": completed.returncode, "error": reason}, error=True)
            if attempts > retries:
                raise StepFailure(step, completed.returncode, reason)
            time.sleep(min(2 ** (attempts - 1), 4))

    def _command(self, name: str) -> tuple[list[str], int]:
        if name == "ingestion":
            cmd = self._python("source_ingestion", "--raw-root", str(self.raw_root),
                "--config", str(ROOT / "configs/project_foundation.json"),
                "--ingestion-config", str(self.ingestion_config), "run",
                "--start", self.start, "--end", self.end, "--stream", self.stream,
                "--resume")
            return cmd, 2
        if name == "bronze":
            return self._python("bronze_loading", "--run-id", self.run_id,
                "range", "--raw-root", str(self.raw_root), "--config", str(self.config),
                "--start", self.start, "--end", self.end, "--stream", self.stream), 0
        if name == "silver":
            return self._python("silver_transformation", "run", "--raw-root", str(self.raw_root)), 0
        if name == "data_quality":
            return self._python("data_quality", "run", "--raw-root", str(self.raw_root)), 0
        if name == "gold":
            return self._python("gold_analytics_marts", "build"), 0
        if name == "publish":
            return [], 0
        raise ValueError(f"unknown step: {name}")

    def _execute(self, name: str) -> dict:
        if name == "raw_snapshot":
            streams = (("monthly_overview", "book_details") if self.stream == "both" else
                       ("monthly_overview",) if self.stream == "overview" else ("book_details",))
            verified = []
            for month in iter_periods(self.start, self.end):
                for stream in streams:
                    path, manifest = latest_complete_snapshot(self.raw_root, stream, month)
                    verified.append({"snapshot_id": manifest["snapshot_id"], "stream": stream,
                        "period": month,
                        "manifest_sha256": hashlib.sha256(
                            (path / "manifest.json").read_bytes()).hexdigest(),
                        "row_count": manifest["row_count"]})
            return {"status": "COMPLETE", "verified_count": len(verified),
                    "snapshots": verified}
        if name == "publish":
            raise ValueError("publish must validate the Gold result in the current run")
        command, retries = self._command(name)
        if not command:
            return {"status": "SUCCEEDED"}
        result = self._run_process(name, command, retries=retries)
        if name == "gold":
            reports = [record for record in result["records"] if isinstance(record, dict)
                       and record.get("data_version") and record.get("outcome")]
            if len(reports) != 1 or reports[0]["outcome"] not in ("PUBLISHED", "REUSED"):
                raise ValueError("Gold command did not report one published data_version")
            result["data_version"] = reports[0]["data_version"]
        return result

    def _publish(self, conn) -> dict:
        gold = conn.execute("""SELECT result_json FROM ops.pipeline_run_steps
            WHERE run_id=%s AND step_name='gold' AND status='SUCCEEDED'""",
            (self.run_id,)).fetchone()
        if not gold or not gold[0] or not gold[0].get("data_version"):
            raise ValueError("run has no successful Gold data_version")
        from .recovery import validate_publication
        report = validate_publication(conn, gold[0]["data_version"])
        if not report["current"]:
            raise ValueError("Gold data_version is not the current publication")
        return report

    def _ensure_dependencies(self, conn, name: str) -> None:
        for dependency in self.steps[name].dependencies:
            row = conn.execute("""SELECT status FROM ops.pipeline_run_steps
                WHERE run_id=%s AND step_name=%s""", (self.run_id, dependency)).fetchone()
            if row is None or row[0] != "SUCCEEDED":
                raise ValueError(f"step {name} requires SUCCEEDED dependency {dependency} in run {self.run_id}")

    def run(self) -> dict:
        foundation = self.config.read_bytes()
        ingest = self.ingestion_config.read_bytes()
        scope = json.loads(foundation)
        months = list(iter_periods(self.start, self.end))
        if months[0] < scope["period_start"] or months[-1] > scope["period_end"]:
            raise ValueError("requested range outside configured range")
        if self.stream not in ("overview", "detail", "both"):
            raise ValueError(f"unknown stream: {self.stream}")
        config_hash = hashlib.sha256(foundation + b"\n" + ingest).hexdigest()
        lock_keys = refresh_lock_keys(self.start, self.end, self.stream)
        with connect_database() as conn:
            conn.execute(MIGRATION.read_text(encoding="utf-8"))
            if not acquire_refresh_locks(conn, lock_keys):
                raise ValueError("another refresh holds this period/stream scope")
            run_started = False
            try:
                existing = conn.execute("SELECT operation,status,details,config_sha256 FROM ops.pipeline_runs WHERE run_id=%s",
                                        (self.run_id,)).fetchone()
                if existing is None:
                    if self.resuming or self.partial_selection:
                        raise ValueError("selected steps require an existing refresh run")
                    conn.execute("""INSERT INTO ops.pipeline_runs
                        (run_id,operation,status,config_sha256,details)
                        VALUES (%s,'REFRESH','CREATED',%s,%s)""",
                        (self.run_id, config_hash, json.dumps({"start": self.start,
                         "end": self.end, "stream": self.stream})))
                elif existing[0] != "REFRESH" or existing[1] not in ("FAILED", "CREATED",
                                                                        "EXTRACTING", "RAW_READY",
                                                                        "BRONZE_READY", "SILVER_VALIDATED",
                                                                        "GOLD_VALIDATED"):
                    raise ValueError("run_id can only resume an incomplete/failed refresh")
                if existing is not None:
                    details = existing[2]
                    if (details.get("start") != self.start or details.get("end") != self.end
                            or details.get("stream") != self.stream):
                        raise ValueError("resume scope differs from the original run")
                    if existing[3] != config_hash:
                        raise ValueError("resume config differs from the original run")
                conn.execute("""UPDATE ops.pipeline_runs SET status='EXTRACTING',
                    finished_at=NULL,details=details - 'error' WHERE run_id=%s""",
                             (self.run_id,))
                run_started = True
                for name in self.requested:
                    self._ensure_dependencies(conn, name)
                    previous = conn.execute("""SELECT status FROM ops.pipeline_run_steps
                        WHERE run_id=%s AND step_name=%s""", (self.run_id, name)).fetchone()
                    if previous and previous[0] == "SUCCEEDED":
                        emit({"event": "step_skipped", "run_id": self.run_id,
                              "step": name, "reason": "already_succeeded"})
                        continue
                    conn.execute("""INSERT INTO ops.pipeline_run_steps
                        (run_id,step_name,status,started_at)
                        VALUES (%s,%s,'RUNNING',now()) ON CONFLICT (run_id,step_name)
                        DO UPDATE SET status='RUNNING',started_at=now(),finished_at=NULL,
                          elapsed_seconds=NULL,error_json=NULL,result_json=NULL""",
                        (self.run_id, name))
                    started = time.monotonic()
                    try:
                        result = self._publish(conn) if name == "publish" else self._execute(name)
                    except Exception as exc:
                        elapsed = round(time.monotonic() - started, 3)
                        error_json = {"type": type(exc).__name__, "message": str(exc)[:ERROR_LIMIT]}
                        conn.execute("""UPDATE ops.pipeline_run_steps SET status='FAILED',
                            finished_at=now(),elapsed_seconds=%s,error_json=%s WHERE run_id=%s AND step_name=%s""",
                            (elapsed, json.dumps(error_json), self.run_id, name))
                        raise
                    elapsed = round(time.monotonic() - started, 3)
                    conn.execute("""UPDATE ops.pipeline_run_steps SET status='SUCCEEDED',
                        finished_at=now(),elapsed_seconds=%s,result_json=%s
                        WHERE run_id=%s AND step_name=%s""",
                        (elapsed, json.dumps(result, ensure_ascii=False, default=str), self.run_id, name))
                    lifecycle = {"ingestion": "EXTRACTING", "raw_snapshot": "RAW_READY",
                        "bronze": "BRONZE_READY", "silver": "SILVER_VALIDATED",
                        "data_quality": "SILVER_VALIDATED", "gold": "GOLD_VALIDATED",
                        "publish": "PUBLISHED"}[name]
                    conn.execute("UPDATE ops.pipeline_runs SET status=%s WHERE run_id=%s",
                                 (lifecycle, self.run_id))
                    emit({"event": "step_succeeded", "run_id": self.run_id,
                          "step": name, "elapsed_seconds": elapsed, "result": result})
                complete = conn.execute("""SELECT status FROM ops.pipeline_run_steps
                    WHERE run_id=%s AND step_name='publish'""", (self.run_id,)).fetchone()
                complete = bool(complete and complete[0] == "SUCCEEDED")
                conn.execute("""UPDATE ops.pipeline_runs SET
                    finished_at=CASE WHEN %s THEN now() ELSE NULL END WHERE run_id=%s""",
                    (complete, self.run_id))
            except Exception as exc:
                if run_started:
                    conn.execute("""UPDATE ops.pipeline_runs SET status='FAILED',finished_at=now(),
                        details=details || %s WHERE run_id=%s""",
                        (json.dumps({"error": {"type": type(exc).__name__,
                         "message": str(exc)[:ERROR_LIMIT]}}), self.run_id))
                emit({"event": "pipeline_failed", "run_id": self.run_id,
                      "error": {"type": type(exc).__name__, "message": str(exc)[:ERROR_LIMIT]}}, error=True)
                raise
            finally:
                release_refresh_locks(conn, lock_keys)
        final_status = "PUBLISHED" if "publish" in self.requested else "PARTIAL"
        return {"run_id": self.run_id, "status": final_status,
                "steps": self.requested, "start": self.start, "end": self.end,
                "stream": self.stream}
