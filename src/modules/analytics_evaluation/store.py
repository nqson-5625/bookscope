"""Persist reports by the exact, verified Decision Support input."""

from __future__ import annotations

from datetime import date
from hashlib import sha256
import json
from pathlib import Path

from psycopg.types.json import Jsonb

from modules.decision_support import store as decision_store
from modules.incident_awareness import store as incident_store
from modules.trend_analytics import store as trend_store
from modules.trend_analytics.analysis import load_policy as load_trend_policy
from .analysis import EvaluationPolicy, HORIZON, evaluate, load_policy, trend_sensitivity


ROOT = decision_store.ROOT
CONFIG = ROOT / "configs/analytics_evaluation.json"
MIGRATION = ROOT / "sql/analytics_evaluation/001_reports.sql"
SOURCE_KEYS = ("data_version", "trend_rules_version", "incident_policy_version", "score_version")
REPORT_KEY = """data_version=%s AND trend_rules_version=%s AND incident_policy_version=%s
                AND score_version=%s AND evaluation_version=%s"""


def migrate(conn) -> None:
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('bookscope-evaluation-ddl',0))")
        if conn.execute("SELECT to_regclass('ds.evaluation_reports')").fetchone()[0] is None:
            conn.execute(MIGRATION.read_text(encoding="utf-8"))


def result_digest(report: dict) -> str:
    body = json.dumps(report, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode()
    return sha256(b"bookscope-evaluation-report-v1\n" + body).hexdigest()


def code_sha256() -> str:
    files = [MIGRATION, ROOT / "src/modules/book_formats.py", *Path(__file__).parent.glob("*.py"),
             ROOT / "src/modules/trend_analytics/analysis.py",
             ROOT / "src/modules/decision_support/analysis.py",
             ROOT / "src/modules/incident_awareness/analysis.py"]
    digest = sha256()
    for path in sorted(files):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def current_decision(conn) -> tuple[str, str, str, str] | None:
    row = conn.execute("""SELECT d.data_version,d.trend_rules_version,d.incident_policy_version,
         d.score_version FROM ops.current_decision_run d
        JOIN ops.decision_runs r USING
          (data_version,trend_rules_version,incident_policy_version,score_version)
        JOIN ops.current_publication g ON g.id=1 AND g.data_version=d.data_version
        JOIN ops.current_trend_run t ON t.id=1 AND t.data_version=d.data_version
          AND t.rules_version=d.trend_rules_version
        JOIN ops.current_incident_run i ON i.id=1 AND i.data_version=d.data_version
          AND i.trend_rules_version=d.trend_rules_version AND i.policy_version=d.incident_policy_version
        WHERE d.id=1 AND r.status='SUCCEEDED'""").fetchone()
    return tuple(row) if row else None


def _decision(conn, requested: tuple[str, ...] | None) -> tuple[str, ...]:
    source = requested if requested is not None else current_decision(conn)
    if source is None:
        raise ValueError("no current successful decision run")
    if len(source) != 4 or len(source[0]) != 64 or any(
            char not in "0123456789abcdef" for char in source[0]):
        raise ValueError("provide a Gold SHA-256 followed by Trend, Incident and Decision versions")
    return source


def _inputs(conn, source: tuple[str, ...], trend_config: bytes) -> dict:
    decision = decision_store.validate(conn, *source)
    expected = conn.execute("""SELECT config_sha256 FROM ops.trend_runs
        WHERE data_version=%s AND rules_version=%s""", source[:2]).fetchone()[0].strip()
    if sha256(trend_config).hexdigest() != expected:
        raise ValueError("Trend config differs from the published run; supply its --trend-config")
    incident = conn.execute("""SELECT result_sha256,overview_count,book_count,comparison_count
        FROM ops.incident_runs WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s""",
                            source[:3]).fetchone()
    rows = incident_store._stored_rows(conn, *source[:3])
    incident_digest = incident_store.result_digest(*rows)
    if tuple(map(len, rows[1:])) != incident[1:] or incident_digest != incident[0].strip():
        raise ValueError("persisted incident rows differ from the published result")
    return {"decision_result_sha256": decision["result_sha256"],
            "incident_result_sha256": incident_digest,
            "trend_config_sha256": expected, "decision_rows": decision["score_count"]}


def _build(conn, source: tuple[str, ...], policy: EvaluationPolicy,
           trend_config: bytes, foundation: dict, provenance: dict) -> dict:
    scope = foundation["detail_selection"]
    earliest = date.fromisoformat(max(scope["backtest_earliest_evaluation_month"],
                                      scope["selection_end"]) + "-01")
    months = trend_store._months(conn, source[0])
    books = decision_store._incident_books(conn, *source[:3])
    scores = decision_store._stored_rows(conn, source)
    result = evaluate(months, scores, books, earliest, policy)
    result["trend_sensitivity"] = trend_sensitivity(
        months, books, date.fromisoformat(result["folds"][0]["evaluation_month"]),
        load_trend_policy(json.loads(trend_config), "book"), policy.trend_thresholds)
    return {**dict(zip(SOURCE_KEYS, source)), **provenance, "evaluation_version": policy.version,
            "scope_id": "SELECTED_DETAIL", "first_allowed_month": earliest.isoformat(),
            "last_observation_month": months[-1].isoformat(), "top_k": policy.top_k,
            "horizon_months": HORIZON, "continuation_ratio": str(policy.continuation_ratio),
            "weight_scenarios": {key: [str(value) for value in weights]
                                 for key, weights in policy.weights.items()},
            **result}


def _stored(conn, identity: tuple[str, ...]) -> tuple | None:
    return conn.execute(f"""SELECT decision_result_sha256,code_sha256,config_sha256,report_sha256,
                           report,created_at FROM ds.evaluation_reports WHERE {REPORT_KEY}""",
                        identity).fetchone()


def _checked_report(row: tuple | None, decision_digest: str) -> dict:
    if row is None:
        raise ValueError("evaluation report does not exist for this input and version")
    if row[0].strip() != decision_digest or result_digest(row[4]) != row[3].strip():
        raise ValueError("evaluation report or its input digest differs")
    return row[4]


def _summary(report: dict, outcome: str) -> dict:
    keys = (*SOURCE_KEYS, "evaluation_version", "scope_id", "top_k", "horizon_months", "by_mode")
    return {**{key: report[key] for key in keys}, "fold_count": len(report["folds"]),
            "report_sha256": result_digest(report), "status": "SUCCEEDED", "outcome": outcome}


def execute(conn, *, action: str, config: Path = CONFIG, trend_config: Path = trend_store.CONFIG,
            requested: tuple[str, ...] | None = None) -> dict:
    if action not in ("run", "status", "show", "validate", "replay"):
        raise ValueError(f"unknown evaluation action: {action}")
    config_bytes = config.read_bytes()
    policy = load_policy(json.loads(config_bytes))
    if action == "run":
        migrate(conn)
    if action == "status":
        if conn.execute("SELECT to_regclass('ds.evaluation_reports')").fetchone()[0] is None:
            return {"evaluation_version": policy.version, "status": "PENDING"}
        source = _decision(conn, requested) if requested is not None else current_decision(conn)
        if source is None:
            return {"evaluation_version": policy.version, "status": "PENDING"}
        row = _stored(conn, (*source, policy.version))
        return {"evaluation_version": policy.version, **dict(zip(SOURCE_KEYS, source)),
                "status": "SUCCEEDED" if row else "PENDING",
                "created_at": row[5].isoformat() if row else None,
                "report_sha256": row[3].strip() if row else None}

    with conn.transaction():
        source = _decision(conn, requested)
        identity = (*source, policy.version)
        if conn.execute("SELECT to_regclass('ds.evaluation_reports')").fetchone()[0] is None:
            raise ValueError("evaluation report storage is not installed; run evaluation first")
        if action == "run":
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
                         ("bookscope-evaluation:" + json.dumps(identity),))
        row = _stored(conn, identity)
        if action in ("show", "validate"):
            if row is None:
                raise ValueError("evaluation report does not exist for this input and version")
            decision = decision_store.validate(conn, *source)
            report = _checked_report(row, decision["result_sha256"])
            return report if action == "show" else _summary(report, "VALIDATED")

        trend_bytes = trend_config.read_bytes()
        input_data = _inputs(conn, source, trend_bytes)
        decision_digest = input_data["decision_result_sha256"]
        foundation = json.loads(decision_store.FOUNDATION.read_bytes())
        config_digest = sha256(config_bytes)
        months = trend_store._months(conn, source[0])
        config_digest.update(json.dumps({
            "period_start": months[0].strftime("%Y-%m"), "period_end": months[-1].strftime("%Y-%m"),
            "detail_selection": foundation["detail_selection"]},
            sort_keys=True, separators=(",", ":")).encode())
        config_hash, code_hash = config_digest.hexdigest(), code_sha256()
        if row:
            report = _checked_report(row, decision_digest)
            if (row[1].strip(), row[2].strip()) != (code_hash, config_hash):
                raise ValueError("evaluation code or config changed; bump evaluation_version")
            if action == "run":
                return _summary(report, "REUSED")
        elif action == "replay":
            raise ValueError("evaluation report does not exist for this input and version")
        report = _build(conn, source, policy, trend_bytes, foundation, input_data)
        digest = result_digest(report)
        if action == "replay":
            if digest != row[3].strip():
                raise ValueError("evaluation replay differs from the stored report")
            return _summary(report, "REPRODUCED")
        conn.execute("""INSERT INTO ds.evaluation_reports
            (data_version,trend_rules_version,incident_policy_version,score_version,evaluation_version,
             decision_result_sha256,code_sha256,config_sha256,report_sha256,report)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                     (*identity, decision_digest, code_hash, config_hash, digest, Jsonb(report)))
        return _summary(report, "CREATED")
