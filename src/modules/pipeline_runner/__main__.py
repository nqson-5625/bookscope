"""Run, inspect, validate, and replay the BookScope pipeline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from dotenv import load_dotenv
import psycopg

from modules.periods import add_period_args
from modules.bronze_loading import connect_database

from .logging import emit
from .recovery import pinned_snapshot, validate_publication
from .registry import STEP_NAMES
from .runner import MIGRATION, ROOT, PipelineRunner


def status(conn) -> dict:
    conn.execute(MIGRATION.read_text(encoding="utf-8"))
    row = conn.execute("""SELECT run_id,operation,status,started_at,finished_at,
        config_sha256,details FROM ops.pipeline_runs
        ORDER BY started_at DESC,run_id DESC LIMIT 1""").fetchone()
    run = None
    if row:
        steps = conn.execute("""SELECT step_name,status,started_at,finished_at,
            elapsed_seconds,result_json,error_json FROM ops.pipeline_run_steps
            WHERE run_id=%s ORDER BY started_at,step_name""", (row[0],)).fetchall()
        run = {"run_id": row[0], "operation": row[1], "status": row[2],
               "started_at": row[3], "finished_at": row[4],
               "config_sha256": row[5], "details": row[6],
               "steps": [{"name": s[0], "status": s[1], "started_at": s[2],
                          "finished_at": s[3], "elapsed_seconds": s[4],
                          "result": s[5], "error": s[6]} for s in steps]}
    dq_gate = None
    if conn.execute("SELECT to_regclass('ops.dq_runs')").fetchone()[0]:
        gate = conn.execute("""SELECT run_id::text,status,expected_period_scopes,
            matched_period_scopes,block_count,source_state_matches
            FROM ops.dq_gate""").fetchone()
        if gate:
            dq_gate = {"run_id": gate[0], "status": gate[1], "expected": gate[2],
                       "matched": gate[3], "blocks": gate[4],
                       "source_state_matches": gate[5]}
    publication = None
    if conn.execute("SELECT to_regclass('ops.current_publication')").fetchone()[0]:
        current = conn.execute("""SELECT p.data_version,p.status,p.published_at,
            p.output_sha256,p.dq_run_id::text FROM ops.current_publication c
            JOIN ops.data_publications p USING(data_version) WHERE c.id=1""").fetchone()
        if current:
            publication = {"data_version": current[0].strip(), "status": current[1],
                           "published_at": current[2], "output_sha256": current[3].strip(),
                           "dq_run_id": current[4]}
    return {"run": run, "dq_gate": dq_gate, "current_publication": publication}


def replay(snapshot_id: str | None) -> dict:
    with connect_database() as conn:
        current = conn.execute("SELECT data_version FROM ops.current_publication WHERE id=1").fetchone()
        if current is None:
            raise ValueError("no current publication to replay")
        version = current[0].strip()
        before = validate_publication(conn, version)
        if snapshot_id and pinned_snapshot(conn, snapshot_id) is None:
            raise ValueError(f"snapshot is not pinned to current publication: {snapshot_id}")
    runner = PipelineRunner()
    result = runner._run_process("gold_replay", runner._python("gold_analytics_marts", "replay"))
    reports = [r for r in result["records"] if isinstance(r, dict) and r.get("data_version")]
    if len(reports) != 1 or reports[0].get("outcome") != "REUSED" or reports[0]["data_version"] != version:
        raise ValueError("Gold replay did not reproduce the current data_version")
    with connect_database() as conn:
        after = validate_publication(conn, version)
    if not after["current"] or after["output_sha256"] != before["output_sha256"]:
        raise ValueError("publication changed during replay")
    return {"status": "REPLAYED", "snapshot_id": snapshot_id,
            "data_version": version, "gold": reports[0], "validation": after}


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    refresh = commands.add_parser("refresh", help="Run or resume pipeline steps")
    add_period_args(commands.add_parser("plan", help="Resolve months without loading data"))
    add_period_args(refresh)
    refresh.add_argument("--stream", choices=("overview", "detail", "both"))
    refresh.add_argument("--raw-root", type=Path)
    refresh.add_argument("--run-id")
    selection = refresh.add_mutually_exclusive_group()
    selection.add_argument("--from-step", choices=STEP_NAMES)
    selection.add_argument("--only-step", choices=STEP_NAMES)
    commands.add_parser("status", help="Show the latest run and current gates")
    validate = commands.add_parser("validate", help="Verify a published version")
    validate.add_argument("--publication", required=True)
    offline = commands.add_parser("replay", help="Rebuild the current publication offline")
    offline.add_argument("--snapshot-id")
    args = parser.parse_args(argv)
    if args.command == "plan":
        report = PipelineRunner(start=args.start, end=args.end, detail_scope=args.detail_scope).plan()
    elif args.command == "refresh":
        report = PipelineRunner(start=args.start, end=args.end, stream=args.stream,
                                detail_scope=args.detail_scope, raw_root=args.raw_root, run_id=args.run_id,
                                from_step=args.from_step, only_step=args.only_step).run()
    elif args.command == "status":
        with connect_database() as conn:
            report = status(conn)
    elif args.command == "validate":
        with connect_database() as conn:
            report = validate_publication(conn, args.publication)
    else:
        report = replay(args.snapshot_id)
    emit(report)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, KeyError, json.JSONDecodeError,
            psycopg.Error) as exc:
        emit({"error": {"type": type(exc).__name__, "message": str(exc)}}, error=True)
        raise SystemExit(1)
