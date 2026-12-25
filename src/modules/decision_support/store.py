"""Version, verify, and serve decision scores from published incident facts."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from modules.book_formats import FORMATS
from modules.incident_awareness import store as incident_store
from modules.trend_analytics import store as trend_store
from .analysis import ScorePolicy, load_policy, score_books


ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "sql/decision_support/001_scores.sql"
CONFIG = ROOT / "configs/decision_support.json"
FOUNDATION = ROOT / "configs/project_foundation.json"
SCORE_COLUMNS = (
    "data_version", "trend_rules_version", "incident_policy_version", "score_version",
    "incident_mode", "scope_id", "book_record_key", "evaluation_month", "format_key",
    "score", "rank", "component_scores", "evidence_window", "summary_metrics",
    "reliability_status", "context_months", "excluded_months", "reason_codes",
    "limitation_codes",
)
JSON_COLUMNS = {"component_scores", "evidence_window", "summary_metrics"}


def migrate(conn) -> None:
    conn.execute(MIGRATION.read_text(encoding="utf-8"))


def _canonical(value: dict) -> bytes:
    def encode(item):
        if isinstance(item, date):
            return item.isoformat()
        if isinstance(item, Decimal):
            return format(item, "f")
        raise TypeError(f"unsupported decision result value: {type(item).__name__}")
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=encode).encode("utf-8")


def result_digest(rows: list[dict]) -> str:
    digest = sha256(b"decision-results-v1\n")
    for row in rows:
        digest.update(_canonical(row) + b"\n")
    return digest.hexdigest()


def code_sha256() -> str:
    digest = sha256()
    files = [MIGRATION, ROOT / "src/modules/book_formats.py", *Path(__file__).parent.glob("*.py")]
    for path in sorted(files):
        digest.update(str(path.relative_to(ROOT)).replace("\\", "/").encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def _validate_policy_scope(policy: ScorePolicy) -> None:
    foundation = json.loads(FOUNDATION.read_text(encoding="utf-8"))
    earliest = date.fromisoformat(
        foundation["detail_selection"]["backtest_earliest_evaluation_month"] + "-01")
    if policy.earliest_month < earliest:
        raise ValueError("decision evaluation precedes cohort leakage gate")


def _identity(version: str, policy: ScorePolicy) -> tuple[str, str, str, str]:
    if len(version) != 64 or any(c not in "0123456789abcdef" for c in version):
        raise ValueError("data_version must be a lowercase SHA-256 digest")
    return (version, policy.trend_rules_version, policy.incident_policy_version,
            policy.score_version)


def _source(conn, version: str, trend: str, incident: str) -> tuple[str, str, str]:
    gold = conn.execute("""SELECT status,output_sha256 FROM ops.data_publications
        WHERE data_version=%s""", (version,)).fetchone()
    trend_run = conn.execute("""SELECT status,gold_output_sha256,result_sha256
        FROM ops.trend_runs WHERE data_version=%s AND rules_version=%s""",
        (version, trend)).fetchone()
    incident_run = conn.execute("""SELECT status,gold_output_sha256,trend_result_sha256,
        result_sha256 FROM ops.incident_runs WHERE data_version=%s
        AND trend_rules_version=%s AND policy_version=%s""",
        (version, trend, incident)).fetchone()
    if (not gold or gold[0] != "PUBLISHED" or not trend_run
            or trend_run[0] != "SUCCEEDED" or trend_run[1] != gold[1]
            or not incident_run or incident_run[0] != "SUCCEEDED"
            or incident_run[1] != gold[1]
            or incident_run[2] != trend_run[2]):
        raise ValueError("decision input requires matching published Gold, Trend, and Incident")
    return gold[1].strip(), trend_run[2].strip(), incident_run[3].strip()


def _incident_books(conn, version: str, trend: str, incident: str) -> dict[str, dict]:
    months = trend_store._months(conn, version)
    expected = set(months)
    books: dict[str, dict] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT book_record_key,month_start,format_key,raw_checkouts,
            excluded_checkouts,incident_ids,excluded FROM ds.incident_books
            WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s
            ORDER BY book_record_key,month_start""", (version, trend, incident))
        for row in cur:
            key, month = row["book_record_key"].strip(), row["month_start"]
            item = books.setdefault(key, {"format_key": row["format_key"], "rows": {}})
            if (not key or month not in expected or month in item["rows"]
                    or item["format_key"] != row["format_key"]):
                raise ValueError("invalid incident book decision grain")
            item["rows"][month] = row
    if not books or any(set(item["rows"]) != expected for item in books.values()):
        raise ValueError("incident books require a complete calendar spine")
    return {key: {"format_key": item["format_key"],
                  "rows": [item["rows"][month] for month in months]}
            for key, item in books.items()}


def _compute(conn, version: str, policy: ScorePolicy) -> list[dict]:
    months = trend_store._months(conn, version)
    if policy.earliest_month not in months or months.index(policy.earliest_month) < 5:
        raise ValueError("decision evaluation needs six calendar months")
    books = _incident_books(conn, version, policy.trend_rules_version,
                            policy.incident_policy_version)
    base = {"data_version": version, "trend_rules_version": policy.trend_rules_version,
            "incident_policy_version": policy.incident_policy_version,
            "score_version": policy.score_version, "scope_id": "SELECTED_DETAIL"}
    return [{**base, **row} for row in score_books(months, books, policy)]


def _stored_rows(conn, identity: tuple[str, str, str, str]) -> list[dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(f"""SELECT {','.join(SCORE_COLUMNS)} FROM ds.decision_scores
            WHERE data_version=%s AND trend_rules_version=%s
              AND incident_policy_version=%s AND score_version=%s
            ORDER BY incident_mode,book_record_key,evaluation_month""", identity)
        return cur.fetchall()


def validate(conn, version: str, trend: str, incident: str, score: str) -> dict:
    identity = (version, trend, incident, score)
    run = conn.execute("""SELECT status,gold_output_sha256,trend_result_sha256,
        incident_result_sha256,result_sha256,score_count,available_count
        FROM ops.decision_runs WHERE data_version=%s AND trend_rules_version=%s
          AND incident_policy_version=%s AND score_version=%s""", identity).fetchone()
    if not run or run[0] != "SUCCEEDED":
        raise ValueError("decision run is not SUCCEEDED")
    if tuple(v.strip() for v in run[1:4]) != _source(conn, version, trend, incident):
        raise ValueError("decision input digest changed")
    rows = _stored_rows(conn, identity)
    digest = result_digest(rows)
    available = sum(row["score"] is not None for row in rows)
    if len(rows) != run[5] or available != run[6] or digest != run[4].strip():
        raise ValueError("persisted decision rows differ from result digest")
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"rows": 0, "scored": 0})
    for row in rows:
        counts[row["incident_mode"]]["rows"] += 1
        counts[row["incident_mode"]]["scored"] += row["score"] is not None
    return {"data_version": version, "trend_rules_version": trend,
            "incident_policy_version": incident, "score_version": score,
            "status": "SUCCEEDED", "result_sha256": digest,
            "score_count": len(rows), "available_count": available,
            "modes": dict(counts)}


def _insert_rows(conn, rows: list[dict]) -> None:
    placeholders = ",".join(["%s"] * len(SCORE_COLUMNS))
    query = f"INSERT INTO ds.decision_scores ({','.join(SCORE_COLUMNS)}) VALUES ({placeholders})"
    def values(row):
        return tuple(Jsonb(row[column]) if column in JSON_COLUMNS and row[column] is not None
                     else row[column] for column in SCORE_COLUMNS)
    with conn.cursor() as cur:
        cur.executemany(query, [values(row) for row in rows])


def _promote(conn, identity: tuple[str, str, str, str]) -> bool:
    current = conn.execute("""SELECT p.data_version,t.rules_version,i.policy_version
        FROM ops.current_publication p
        JOIN ops.current_trend_run t ON t.data_version=p.data_version
        JOIN ops.current_incident_run i ON i.data_version=p.data_version
          AND i.trend_rules_version=t.rules_version
        WHERE p.id=1 AND t.id=1 AND i.id=1""").fetchone()
    if current is None or (current[0].strip(), current[1], current[2]) != identity[:3]:
        return False
    conn.execute("""INSERT INTO ops.current_decision_run
        (id,data_version,trend_rules_version,incident_policy_version,score_version)
        VALUES (1,%s,%s,%s,%s) ON CONFLICT (id) DO UPDATE SET
        data_version=excluded.data_version,
        trend_rules_version=excluded.trend_rules_version,
        incident_policy_version=excluded.incident_policy_version,
        score_version=excluded.score_version,switched_at=now()""", identity)
    return True


def run(conn, *, version: str | None = None, config_path: Path = CONFIG) -> dict:
    config_bytes = config_path.read_bytes()
    policy = load_policy(json.loads(config_bytes))
    _validate_policy_scope(policy)
    config_hash, code_hash = sha256(config_bytes).hexdigest(), code_sha256()
    migrate(conn)
    if version is None:
        current = conn.execute("SELECT data_version FROM ops.current_publication WHERE id=1").fetchone()
        if current is None:
            raise ValueError("no current Gold publication")
        version = current[0].strip()
    identity = _identity(version, policy)
    lock = "bookscope-decision:" + ":".join(identity)
    conn.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", (lock,))
    try:
        source_hashes = _source(conn, *identity[:3])
        incident_store.validate(conn, *identity[:3])
        existing = conn.execute("""SELECT status,gold_output_sha256,trend_result_sha256,
            incident_result_sha256,config_sha256,code_sha256 FROM ops.decision_runs
            WHERE data_version=%s AND trend_rules_version=%s
              AND incident_policy_version=%s AND score_version=%s""", identity).fetchone()
        if existing and existing[0] == "SUCCEEDED":
            if tuple(v.strip() for v in existing[1:]) != (
                    *source_hashes, config_hash, code_hash):
                raise ValueError("decision input, policy, or code changed; bump score_version")
            report = validate(conn, *identity)
            with conn.transaction():
                report["current"] = _promote(conn, identity)
            report["outcome"] = "REUSED"
            return report
        conn.execute("""INSERT INTO ops.decision_runs
            (data_version,trend_rules_version,incident_policy_version,score_version,
             status,gold_output_sha256,trend_result_sha256,incident_result_sha256,
             config_sha256,code_sha256)
            VALUES (%s,%s,%s,%s,'RUNNING',%s,%s,%s,%s,%s)
            ON CONFLICT (data_version,trend_rules_version,incident_policy_version,
                         score_version) DO UPDATE SET
            status='RUNNING',gold_output_sha256=excluded.gold_output_sha256,
            trend_result_sha256=excluded.trend_result_sha256,
            incident_result_sha256=excluded.incident_result_sha256,
            config_sha256=excluded.config_sha256,code_sha256=excluded.code_sha256,
            result_sha256=NULL,score_count=NULL,available_count=NULL,
            error_text=NULL,started_at=now(),finished_at=NULL""",
            (*identity, *source_hashes, config_hash, code_hash))
        try:
            with conn.transaction():
                rows = _compute(conn, version, policy)
                digest = result_digest(rows)
                _insert_rows(conn, rows)
                stored = _stored_rows(conn, identity)
                if len(stored) != len(rows) or result_digest(stored) != digest:
                    raise ValueError("persisted decision result digest mismatch")
                available = sum(row["score"] is not None for row in rows)
                conn.execute("""UPDATE ops.decision_runs SET status='SUCCEEDED',
                    result_sha256=%s,score_count=%s,available_count=%s,
                    finished_at=now() WHERE data_version=%s AND trend_rules_version=%s
                    AND incident_policy_version=%s AND score_version=%s AND status='RUNNING'""",
                    (digest, len(rows), available, *identity))
                current = _promote(conn, identity)
        except Exception as exc:
            conn.execute("""UPDATE ops.decision_runs SET status='FAILED',error_text=%s,
                finished_at=now() WHERE data_version=%s AND trend_rules_version=%s
                AND incident_policy_version=%s AND score_version=%s""",
                (str(exc)[:4000], *identity))
            raise
        counts = {mode: {"rows": 0, "scored": 0} for mode in ("RAW", "FLAGGED", "EXCLUDED")}
        for row in rows:
            counts[row["incident_mode"]]["rows"] += 1
            counts[row["incident_mode"]]["scored"] += row["score"] is not None
        return {"data_version": version, "trend_rules_version": identity[1],
                "incident_policy_version": identity[2], "score_version": identity[3],
                "status": "SUCCEEDED", "outcome": "CREATED", "current": current,
                "result_sha256": digest, "score_count": len(rows),
                "available_count": available, "modes": counts}
    finally:
        conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (lock,))


def replay(conn, *, version: str, config_path: Path = CONFIG) -> dict:
    config_bytes = config_path.read_bytes()
    policy = load_policy(json.loads(config_bytes))
    _validate_policy_scope(policy)
    identity = _identity(version, policy)
    migrate(conn)
    report = validate(conn, *identity)
    metadata = conn.execute("""SELECT config_sha256,code_sha256 FROM ops.decision_runs
        WHERE data_version=%s AND trend_rules_version=%s
        AND incident_policy_version=%s AND score_version=%s""", identity).fetchone()
    if tuple(v.strip() for v in metadata) != (sha256(config_bytes).hexdigest(), code_sha256()):
        raise ValueError("decision policy or code changed; cannot replay this version")
    incident_store.validate(conn, *identity[:3])
    rows = _compute(conn, version, policy)
    if (len(rows) != report["score_count"]
            or sum(row["score"] is not None for row in rows) != report["available_count"]
            or result_digest(rows) != report["result_sha256"]):
        raise ValueError("decision replay differs from published result")
    return {**report, "outcome": "REPRODUCED"}


def status(conn) -> dict:
    migrate(conn)
    latest = conn.execute("""SELECT data_version,trend_rules_version,
        incident_policy_version,score_version,status,started_at,finished_at,
        error_text,score_count,available_count,result_sha256
        FROM ops.decision_runs ORDER BY started_at DESC,data_version DESC LIMIT 1""").fetchone()
    current = conn.execute("""SELECT r.data_version,r.trend_rules_version,
        r.incident_policy_version,r.score_version,r.result_sha256
        FROM ops.current_decision_run c JOIN ops.decision_runs r USING
          (data_version,trend_rules_version,incident_policy_version,score_version)
        JOIN ops.current_publication p ON p.data_version=c.data_version AND p.id=1
        JOIN ops.current_trend_run t ON t.data_version=c.data_version
          AND t.rules_version=c.trend_rules_version AND t.id=1
        JOIN ops.current_incident_run i ON i.data_version=c.data_version
          AND i.trend_rules_version=c.trend_rules_version
          AND i.policy_version=c.incident_policy_version AND i.id=1
        WHERE c.id=1 AND r.status='SUCCEEDED'""").fetchone()
    return {"latest_run": ({"data_version": latest[0].strip(),
                            "trend_rules_version": latest[1],
                            "incident_policy_version": latest[2],
                            "score_version": latest[3], "status": latest[4],
                            "started_at": latest[5], "finished_at": latest[6],
                            "error": latest[7], "score_count": latest[8],
                            "available_count": latest[9],
                            "result_sha256": latest[10].strip() if latest[10] else None}
                           if latest else None),
            "current": ({"data_version": current[0].strip(),
                         "trend_rules_version": current[1],
                         "incident_policy_version": current[2],
                         "score_version": current[3],
                         "result_sha256": current[4].strip()} if current else None)}


def explain(conn, key: str, month: date, mode: str = "FLAGGED") -> dict:
    if mode not in ("RAW", "FLAGGED", "EXCLUDED"):
        raise ValueError("mode must be RAW, FLAGGED, or EXCLUDED")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT s.*,b.title_display,b.creator_raw FROM ds.current_decision_scores s
            JOIN gold.dim_book_record b USING(book_record_key)
            WHERE s.book_record_key=%s AND s.evaluation_month=%s
              AND s.incident_mode=%s""", (key, month, mode))
        row = cur.fetchone()
    if row is None:
        raise ValueError("no current decision result for book, month, and mode")
    row["data_version"] = row["data_version"].strip()
    row["book_record_key"] = row["book_record_key"].strip()
    return row


def compare(conn, key: str, month: date) -> dict:
    return {mode: explain(conn, key, month, mode) for mode in ("RAW", "FLAGGED", "EXCLUDED")}


def top(conn, month: date, format_key: str, mode: str = "FLAGGED", k: int = 20) -> list[dict]:
    if mode not in ("RAW", "FLAGGED", "EXCLUDED") or format_key not in FORMATS:
        raise ValueError("invalid decision mode or format")
    if type(k) is not int or not 1 <= k <= 100:
        raise ValueError("top k must be between 1 and 100")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT s.data_version,s.trend_rules_version,
            s.incident_policy_version,s.score_version,s.scope_id,
            s.book_record_key,s.evaluation_month,s.format_key,
            s.incident_mode,s.score,s.rank,s.component_scores,s.summary_metrics,
            s.reliability_status,s.reason_codes,s.limitation_codes,
            b.title_display,b.creator_raw FROM ds.current_decision_scores s
            JOIN gold.dim_book_record b USING(book_record_key)
            WHERE s.evaluation_month=%s AND s.format_key=%s AND s.incident_mode=%s
              AND s.rank<=%s
            ORDER BY s.score DESC,s.book_record_key""", (month, format_key, mode, k))
        rows = cur.fetchall()
    for row in rows:
        row["data_version"] = row["data_version"].strip()
        row["book_record_key"] = row["book_record_key"].strip()
    return rows
