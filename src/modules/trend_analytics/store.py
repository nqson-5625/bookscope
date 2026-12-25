"""Persist deterministic trend results for an immutable Gold publication."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from psycopg.rows import dict_row

from modules.book_formats import FORMATS
from modules.periods import PeriodScope, SELECTED

from .analysis import analyze_series, load_policy


ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "sql/trend_analytics/001_trends.sql"
CONFIG = ROOT / "configs/trend_analytics.json"
OVERVIEW_COLUMNS = ("data_version", "rules_version", "scope_id", "month_start",
                    "format_key", "checkouts", "growth_3m", "growth_status",
                    "trend_label", "history_months", "baseline_median", "baseline_mad",
                    "robust_z", "anomaly_status")
BOOK_COLUMNS = ("data_version", "rules_version", "scope_id", "book_record_key",
                "month_start", "format_key", "observed", "checkouts", "growth_3m",
                "growth_status", "trend_label", "history_months", "baseline_median",
                "baseline_mad", "robust_z", "anomaly_status")


def migrate(conn) -> None:
    conn.execute(MIGRATION.read_text(encoding="utf-8"))


def _canonical(value: dict) -> bytes:
    def encode(item):
        if isinstance(item, date):
            return item.isoformat()
        if isinstance(item, Decimal):
            return format(item, "f")
        raise TypeError(f"unsupported result value: {type(item).__name__}")
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=encode).encode("utf-8")


def result_digest(overview: list[dict], books: list[dict]) -> str:
    digest = sha256(b"trend-results-v1\n")
    for name, rows in (("overview", overview), ("books", books)):
        digest.update(name.encode() + b"\n")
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


def _months(conn, version: str) -> list[date]:
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute("""SELECT month_start, stream, scope_id
            FROM ops.publication_snapshots WHERE data_version=%s""", (version,)).fetchall()
    period = PeriodScope.from_selection(rows)
    if period.detail_scope != SELECTED:
        raise ValueError("optional cohort analytics require SELECTED_DETAIL")
    return [date.fromisoformat(month + "-01") for month in period.months]


def _gold_rows(conn, version: str, months: list[date]) -> tuple[dict, dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT month_start,format_key,checkouts
            FROM gold.monthly_overview WHERE data_version=%s
            ORDER BY format_key,month_start""", (version,))
        overview = cur.fetchall()
        cur.execute("""SELECT book_record_key,month_start,format_key,observed,checkouts
            FROM gold.book_monthly_features WHERE data_version=%s
            ORDER BY book_record_key,month_start""", (version,))
        books = cur.fetchall()
    expected = set(months)
    by_format: dict[str, dict[date, int]] = defaultdict(dict)
    for row in overview:
        format_key, month = row["format_key"], row["month_start"]
        if (format_key not in FORMATS or month not in expected
                or month in by_format[format_key] or row["checkouts"] < 0):
            raise ValueError("invalid Gold overview grain or checkouts")
        by_format[format_key][month] = row["checkouts"]
    if {row["month_start"] for row in overview} != expected:
        raise ValueError("Gold overview must cover every selected month")
    by_book: dict[str, dict] = {}
    for row in books:
        key, month = row["book_record_key"].strip(), row["month_start"]
        item = by_book.setdefault(key, {"format_key": row["format_key"], "values": {}})
        if (not key or month not in expected or month in item["values"]
                or row["format_key"] not in by_format
                or (row["observed"] and month not in by_format[row["format_key"]])
                or row["format_key"] != item["format_key"]
                or row["observed"] != (row["checkouts"] is not None)
                or (row["checkouts"] is not None and row["checkouts"] < 0)):
            raise ValueError("invalid Gold book feature grain or observation")
        item["values"][month] = row["checkouts"]
    if not by_book or any(set(item["values"]) != expected for item in by_book.values()):
        raise ValueError("Gold book features must have a complete calendar spine")
    return by_format, by_book


def _compute(conn, version: str, rules: str, config: dict) -> tuple[list[dict], list[dict]]:
    months = _months(conn, version)
    by_format, by_book = _gold_rows(conn, version, months)
    overview_rows = []
    for format_key in sorted(by_format):
        # Keep gaps in the calendar for rolling metrics, emitting only source pairs.
        values = [by_format[format_key].get(month) for month in months]
        for month, value, metrics in zip(months, values,
                                          analyze_series(values, load_policy(config, "overview"))):
            if value is None:
                continue
            overview_rows.append({"data_version": version, "rules_version": rules,
                                  "scope_id": "ALL_ELIGIBLE_AGG", "month_start": month,
                                  "format_key": format_key, "checkouts": value, **metrics})
    book_rows = []
    book_policy = load_policy(config, "book")
    for key in sorted(by_book):
        item = by_book[key]
        values = [item["values"][month] for month in months]
        for month, value, metrics in zip(months, values, analyze_series(values, book_policy)):
            book_rows.append({"data_version": version, "rules_version": rules,
                              "scope_id": "SELECTED_DETAIL", "book_record_key": key,
                              "month_start": month, "format_key": item["format_key"],
                              "observed": value is not None, "checkouts": value, **metrics})
    return overview_rows, book_rows


def _stored_rows(conn, version: str, rules: str) -> tuple[list[dict], list[dict]]:
    def read(table: str, columns: tuple[str, ...], order: str) -> list[dict]:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(f"SELECT {','.join(columns)} FROM ds.{table} "
                        f"WHERE data_version=%s AND rules_version=%s ORDER BY {order}",
                        (version, rules))
            return cur.fetchall()
    return (read("overview_trends", OVERVIEW_COLUMNS, "format_key,month_start"),
            read("book_trends", BOOK_COLUMNS, "book_record_key,month_start"))


def validate(conn, version: str, rules: str) -> dict:
    run = conn.execute("""SELECT status,result_sha256,overview_count,book_count,
        gold_output_sha256 FROM ops.trend_runs WHERE data_version=%s AND rules_version=%s""",
        (version, rules)).fetchone()
    if not run or run[0] != "SUCCEEDED":
        raise ValueError("trend run is not SUCCEEDED")
    source = conn.execute("""SELECT status,output_sha256 FROM ops.data_publications
        WHERE data_version=%s""", (version,)).fetchone()
    if not source or source[0] != "PUBLISHED" or source[1] != run[4]:
        raise ValueError("Gold publication or digest differs from trend input")
    overview, books = _stored_rows(conn, version, rules)
    digest = result_digest(overview, books)
    if (len(overview) != run[2] or len(books) != run[3]
            or digest != run[1].strip()):
        raise ValueError("persisted trend rows differ from result digest")
    return {"data_version": version, "rules_version": rules, "status": run[0],
            "result_sha256": digest, "overview_count": len(overview),
            "book_count": len(books),
            "overview_anomalies": sum(r["anomaly_status"] in ("HIGH", "LOW") for r in overview),
            "book_anomalies": sum(r["anomaly_status"] in ("HIGH", "LOW") for r in books)}


def _promote(conn, version: str, rules: str) -> bool:
    current = conn.execute("SELECT data_version FROM ops.current_publication WHERE id=1").fetchone()
    if current is None or current[0].strip() != version:
        return False
    conn.execute("""INSERT INTO ops.current_trend_run(id,data_version,rules_version)
        VALUES (1,%s,%s) ON CONFLICT (id) DO UPDATE SET
        data_version=excluded.data_version,rules_version=excluded.rules_version,
        switched_at=now()""", (version, rules))
    return True


def _insert_rows(conn, table: str, columns: tuple[str, ...], rows: list[dict]) -> None:
    placeholders = ",".join(["%s"] * len(columns))
    query = f"INSERT INTO ds.{table} ({','.join(columns)}) VALUES ({placeholders})"
    with conn.cursor() as cur:
        cur.executemany(query, [tuple(row[column] for column in columns) for row in rows])


def run(conn, *, version: str | None = None, config_path: Path = CONFIG) -> dict:
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    if (not isinstance(config, dict) or not isinstance(config.get("rules_version"), str)
            or not config["rules_version"].strip()):
        raise ValueError("trend rules_version is required")
    load_policy(config, "overview")
    load_policy(config, "book")
    rules = config["rules_version"]
    config_hash = sha256(config_bytes).hexdigest()
    code_hash = code_sha256()
    migrate(conn)
    if version is None:
        current = conn.execute("SELECT data_version FROM ops.current_publication WHERE id=1").fetchone()
        if current is None:
            raise ValueError("no current Gold publication")
        version = current[0].strip()
    if len(version) != 64 or any(c not in "0123456789abcdef" for c in version):
        raise ValueError("data_version must be a lowercase SHA-256 digest")
    lock = f"bookscope-trend:{version}:{rules}"
    conn.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", (lock,))
    try:
        source = conn.execute("""SELECT status,output_sha256 FROM ops.data_publications
            WHERE data_version=%s""", (version,)).fetchone()
        if source is None or source[0] != "PUBLISHED":
            raise ValueError("trend input must be a PUBLISHED Gold version")
        gold_hash = source[1].strip()
        existing = conn.execute("""SELECT status,gold_output_sha256,config_sha256,code_sha256
            FROM ops.trend_runs WHERE data_version=%s AND rules_version=%s""",
            (version, rules)).fetchone()
        if existing and existing[0] == "SUCCEEDED":
            if (existing[1].strip(), existing[2].strip(), existing[3].strip()) != (
                    gold_hash, config_hash, code_hash):
                raise ValueError("trend rules or Gold input changed; bump rules_version")
            report = validate(conn, version, rules)
            with conn.transaction():
                report["current"] = _promote(conn, version, rules)
            report["outcome"] = "REUSED"
            return report
        conn.execute("""INSERT INTO ops.trend_runs
            (data_version,rules_version,status,gold_output_sha256,config_sha256,code_sha256)
            VALUES (%s,%s,'RUNNING',%s,%s,%s)
            ON CONFLICT (data_version,rules_version) DO UPDATE SET
            status='RUNNING',gold_output_sha256=excluded.gold_output_sha256,
            config_sha256=excluded.config_sha256,code_sha256=excluded.code_sha256,
            result_sha256=NULL,overview_count=NULL,book_count=NULL,error_text=NULL,
            started_at=now(),finished_at=NULL""",
            (version, rules, gold_hash, config_hash, code_hash))
        try:
            with conn.transaction():
                overview, books = _compute(conn, version, rules, config)
                digest = result_digest(overview, books)
                _insert_rows(conn, "overview_trends", OVERVIEW_COLUMNS, overview)
                _insert_rows(conn, "book_trends", BOOK_COLUMNS, books)
                stored_overview, stored_books = _stored_rows(conn, version, rules)
                if (len(stored_overview) != len(overview) or len(stored_books) != len(books)
                        or result_digest(stored_overview, stored_books) != digest):
                    raise ValueError("persisted trend result digest mismatch")
                conn.execute("""UPDATE ops.trend_runs SET status='SUCCEEDED',
                    result_sha256=%s,overview_count=%s,book_count=%s,finished_at=now()
                    WHERE data_version=%s AND rules_version=%s AND status='RUNNING'""",
                    (digest, len(overview), len(books), version, rules))
                current = _promote(conn, version, rules)
        except Exception as exc:
            conn.execute("""UPDATE ops.trend_runs SET status='FAILED',error_text=%s,
                finished_at=now() WHERE data_version=%s AND rules_version=%s""",
                (str(exc)[:4000], version, rules))
            raise
        return {"data_version": version, "rules_version": rules, "outcome": "CREATED",
                "status": "SUCCEEDED", "current": current, "result_sha256": digest,
                "overview_count": len(overview), "book_count": len(books),
                "overview_anomalies": sum(r["anomaly_status"] in ("HIGH", "LOW") for r in overview),
                "book_anomalies": sum(r["anomaly_status"] in ("HIGH", "LOW") for r in books)}
    finally:
        conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (lock,))


def replay(conn, *, version: str, config_path: Path = CONFIG) -> dict:
    """Recompute from published Gold without modifying persisted trend rows."""
    config_bytes = config_path.read_bytes()
    config = json.loads(config_bytes)
    rules = config["rules_version"]
    load_policy(config, "overview")
    load_policy(config, "book")
    migrate(conn)
    report = validate(conn, version, rules)
    metadata = conn.execute("""SELECT config_sha256,code_sha256 FROM ops.trend_runs
        WHERE data_version=%s AND rules_version=%s""", (version, rules)).fetchone()
    if (metadata[0].strip() != sha256(config_bytes).hexdigest()
            or metadata[1].strip() != code_sha256()):
        raise ValueError("trend rules or code changed; cannot replay this version")
    overview, books = _compute(conn, version, rules, config)
    if (len(overview) != report["overview_count"]
            or len(books) != report["book_count"]
            or result_digest(overview, books) != report["result_sha256"]):
        raise ValueError("trend replay differs from published result")
    return {**report, "outcome": "REPRODUCED"}


def status(conn) -> dict:
    migrate(conn)
    latest = conn.execute("""SELECT data_version,rules_version,status,started_at,
        finished_at,error_text,overview_count,book_count,result_sha256
        FROM ops.trend_runs ORDER BY started_at DESC,data_version DESC LIMIT 1""").fetchone()
    current = conn.execute("""SELECT t.data_version,t.rules_version,t.result_sha256,
        t.overview_count,t.book_count FROM ops.current_trend_run c
        JOIN ops.trend_runs t USING(data_version,rules_version)
        JOIN ops.current_publication p ON p.data_version=c.data_version
        WHERE c.id=1 AND p.id=1 AND t.status='SUCCEEDED'""").fetchone()
    return {"latest_run": ({"data_version": latest[0].strip(), "rules_version": latest[1],
                            "status": latest[2], "started_at": latest[3],
                            "finished_at": latest[4], "error": latest[5],
                            "overview_count": latest[6], "book_count": latest[7],
                            "result_sha256": latest[8].strip() if latest[8] else None}
                           if latest else None),
            "current": ({"data_version": current[0].strip(), "rules_version": current[1],
                         "result_sha256": current[2].strip(), "overview_count": current[3],
                         "book_count": current[4]} if current else None)}
