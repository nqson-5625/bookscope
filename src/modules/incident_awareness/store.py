"""Persist incident policy, scenario facts, and KPI/rank sensitivity by version."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from psycopg.rows import dict_row

from modules.trend_analytics import store as trend_store
from modules.trend_analytics.analysis import load_policy as load_trend_policy
from .analysis import Incident, analyze_scenario, competition_ranks, load_policy


ROOT = Path(__file__).resolve().parents[3]
MIGRATION = ROOT / "sql/incident_awareness/001_incidents.sql"
CONFIG = ROOT / "configs/incident_awareness.json"
INCIDENT_COLUMNS = ("data_version", "trend_rules_version", "policy_version",
                    "incident_id", "event_date", "start_month", "end_month",
                    "context_formats", "excluded_formats", "evidence_note", "source_urls")
OVERVIEW_COLUMNS = ("data_version", "trend_rules_version", "policy_version", "scope_id",
                    "month_start", "format_key", "incident_ids", "excluded",
                    "raw_checkouts", "raw_mom", "raw_rolling_3m_sum", "raw_trend_label",
                    "raw_anomaly_status", "excluded_checkouts", "excluded_mom",
                    "excluded_mom_status", "excluded_yoy", "excluded_yoy_status",
                    "excluded_rolling_3m_sum", "excluded_growth_3m",
                    "excluded_growth_status", "excluded_trend_label",
                    "excluded_anomaly_status")
BOOK_COLUMNS = ("data_version", "trend_rules_version", "policy_version", "scope_id",
                "book_record_key", "month_start", "format_key", "incident_ids",
                "excluded", "raw_checkouts", "raw_rolling_3m_sum", "raw_rank",
                "raw_trend_label", "raw_anomaly_status", "excluded_checkouts",
                "excluded_mom", "excluded_mom_status", "excluded_yoy",
                "excluded_yoy_status",
                "excluded_rolling_3m_sum", "excluded_rank", "excluded_growth_3m",
                "excluded_growth_status", "excluded_trend_label",
                "excluded_anomaly_status")
# v1/v2 were published before book-level excluded MoM/YoY fields were added.
# Read their original digest projection without mutating immutable fact rows.
LEGACY_BOOK_COLUMNS = tuple(column for column in BOOK_COLUMNS if column not in (
    "excluded_mom", "excluded_mom_status", "excluded_yoy", "excluded_yoy_status"))
LEGACY_POLICIES = {"incident_v1_2026_12_09", "incident_v2_2026_12_09"}
COMPARISON_COLUMNS = ("data_version", "trend_rules_version", "policy_version",
                      "month_start", "format_key", "incident_ids", "raw_checkouts",
                      "excluded_checkouts", "kpi_status", "raw_ranked_books",
                      "excluded_ranked_books", "rank_status", "top_n",
                      "top_n_overlap", "changed_rank_count")


def migrate(conn) -> None:
    conn.execute(MIGRATION.read_text(encoding="utf-8"))


def _canonical(value: dict) -> bytes:
    def encode(item):
        if isinstance(item, date):
            return item.isoformat()
        if isinstance(item, Decimal):
            return format(item, "f")
        raise TypeError(f"unsupported incident result value: {type(item).__name__}")
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=encode).encode("utf-8")


def result_digest(incidents: list[dict], overview: list[dict], books: list[dict],
                  comparisons: list[dict]) -> str:
    digest = sha256(b"incident-results-v1\n")
    for name, rows in (("incidents", incidents), ("overview", overview),
                       ("books", books), ("comparisons", comparisons)):
        digest.update(name.encode() + b"\n")
        for row in rows:
            digest.update(_canonical(row) + b"\n")
    return digest.hexdigest()


def code_sha256() -> str:
    digest = sha256()
    files = [MIGRATION, ROOT / "src/modules/book_formats.py",
             trend_store.ROOT / "src/modules/trend_analytics/analysis.py",
             *(Path(__file__).parent.glob("*.py"))]
    for path in sorted(files):
        digest.update(str(path.relative_to(ROOT)).replace("\\", "/").encode() + b"\0")
        digest.update(path.read_bytes() + b"\0")
    return digest.hexdigest()


def _identity(version: str, trend: str, policy: str) -> tuple[str, str, str]:
    if len(version) != 64 or any(c not in "0123456789abcdef" for c in version):
        raise ValueError("data_version must be a lowercase SHA-256 digest")
    return version, trend, policy


def _source(conn, version: str, trend: str) -> tuple[str, str]:
    gold = conn.execute("""SELECT status,output_sha256 FROM ops.data_publications
        WHERE data_version=%s""", (version,)).fetchone()
    trend_run = conn.execute("""SELECT status,gold_output_sha256,result_sha256,
        config_sha256 FROM ops.trend_runs WHERE data_version=%s AND rules_version=%s""",
        (version, trend)).fetchone()
    if (not gold or gold[0] != "PUBLISHED" or not trend_run
            or trend_run[0] != "SUCCEEDED" or trend_run[1] != gold[1]):
        raise ValueError("incident input requires matching published Gold and successful Trend")
    trend_config = trend_store.CONFIG.read_bytes()
    if trend_run[3].strip() != sha256(trend_config).hexdigest():
        raise ValueError("trend config differs from published trend run")
    return gold[1].strip(), trend_run[2].strip()


def _raw_kpis(conn, version: str) -> tuple[dict, dict]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT month_start,format_key,mom_change,rolling_3m_sum
            FROM gold.monthly_overview WHERE data_version=%s""", (version,))
        overview = {(r["month_start"], r["format_key"]): r for r in cur.fetchall()}
        cur.execute("""SELECT book_record_key,month_start,rolling_3m_sum
            FROM gold.book_monthly_features WHERE data_version=%s""", (version,))
        books = {(r["book_record_key"].strip(), r["month_start"]): r
                 for r in cur.fetchall()}
    return overview, books


def _compute(conn, version: str, trend: str, policy: str, top_n: int,
             incidents: tuple[Incident, ...]) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    months = trend_store._months(conn, version)
    by_format, by_book = trend_store._gold_rows(conn, version, months)
    trend_overview, trend_books = trend_store._stored_rows(conn, version, trend)
    overview_trends = {(r["month_start"], r["format_key"]): r for r in trend_overview}
    book_trends = {(r["book_record_key"].strip(), r["month_start"]): r for r in trend_books}
    raw_overview, raw_books = _raw_kpis(conn, version)
    if (overview_trends.keys() != raw_overview.keys()
            or len(book_trends) != len(by_book) * len(months)
            or len(raw_books) != len(book_trends)):
        raise ValueError("Gold and Trend incident input grains differ")
    trend_config = json.loads(trend_store.CONFIG.read_text(encoding="utf-8"))
    base = {"data_version": version, "trend_rules_version": trend,
            "policy_version": policy}
    registry = [{**base, "incident_id": i.incident_id, "event_date": i.event_date,
                 "start_month": i.start_month, "end_month": i.end_month,
                 "context_formats": sorted(i.context_formats),
                 "excluded_formats": sorted(i.excluded_formats),
                 "evidence_note": i.evidence_note, "source_urls": list(i.source_urls)}
                for i in incidents]
    overview_rows = []
    for fmt in sorted(by_format):
        values = [by_format[fmt].get(month) for month in months]
        scenario = analyze_scenario(months, values, fmt, incidents,
                                    load_trend_policy(trend_config, "overview"))
        for item in scenario:
            month = item["month_start"]
            if month not in by_format[fmt]:
                continue
            t, raw = overview_trends[(month, fmt)], raw_overview[(month, fmt)]
            if t["checkouts"] != item["raw_checkouts"]:
                raise ValueError("overview Trend and Gold checkouts differ")
            overview_rows.append({**base, "scope_id": "ALL_ELIGIBLE_AGG",
                                  "month_start": month, "format_key": fmt,
                                  "incident_ids": item["context_ids"],
                                  "excluded": bool(item["excluded_ids"]),
                                  "raw_checkouts": item["raw_checkouts"],
                                  "raw_mom": raw["mom_change"],
                                  "raw_rolling_3m_sum": raw["rolling_3m_sum"],
                                  "raw_trend_label": t["trend_label"],
                                  "raw_anomaly_status": t["anomaly_status"],
                                  **{k: item[k] for k in OVERVIEW_COLUMNS
                                     if k.startswith("excluded_") and k != "excluded"}})
    book_rows = []
    for key in sorted(by_book):
        item = by_book[key]
        fmt = item["format_key"]
        values = [item["values"][month] for month in months]
        scenario = analyze_scenario(months, values, fmt, incidents,
                                    load_trend_policy(trend_config, "book"))
        for month, s in zip(months, scenario):
            t, raw = book_trends[(key, month)], raw_books[(key, month)]
            if t["checkouts"] != s["raw_checkouts"] or t["format_key"] != fmt:
                raise ValueError("book Trend and Gold observations differ")
            book_rows.append({**base, "scope_id": "SELECTED_DETAIL",
                              "book_record_key": key, "month_start": month,
                              "format_key": fmt, "incident_ids": s["context_ids"],
                              "excluded": bool(s["excluded_ids"]),
                              "raw_checkouts": s["raw_checkouts"],
                              "raw_rolling_3m_sum": raw["rolling_3m_sum"],
                              "raw_rank": None, "raw_trend_label": t["trend_label"],
                              "raw_anomaly_status": t["anomaly_status"],
                              "excluded_checkouts": s["excluded_checkouts"],
                              "excluded_mom": s["excluded_mom"],
                              "excluded_mom_status": s["excluded_mom_status"],
                              "excluded_yoy": s["excluded_yoy"],
                              "excluded_yoy_status": s["excluded_yoy_status"],
                              "excluded_rolling_3m_sum": s["excluded_rolling_3m_sum"],
                              "excluded_rank": None,
                              "excluded_growth_3m": s["excluded_growth_3m"],
                              "excluded_growth_status": s["excluded_growth_status"],
                              "excluded_trend_label": s["excluded_trend_label"],
                              "excluded_anomaly_status": s["excluded_anomaly_status"]})
    grouped: dict[tuple[date, str], list[dict]] = defaultdict(list)
    for row in book_rows:
        grouped[(row["month_start"], row["format_key"])].append(row)
    comparisons = []
    for o in sorted(overview_rows, key=lambda r: (r["format_key"], r["month_start"])):
        month, fmt = o["month_start"], o["format_key"]
        candidates = grouped[(month, fmt)]
        raw_volumes = {r["book_record_key"]: r["raw_rolling_3m_sum"] for r in candidates}
        excluded_volumes = {r["book_record_key"]: r["excluded_rolling_3m_sum"]
                            for r in candidates}
        raw_ranks = competition_ranks(raw_volumes)
        excluded_ranks = competition_ranks(excluded_volumes)
        for row in candidates:
            key = row["book_record_key"]
            row["raw_rank"], row["excluded_rank"] = raw_ranks[key], excluded_ranks[key]
        raw_eligible = {key for key, rank in raw_ranks.items() if rank is not None}
        excluded_eligible = {key for key, rank in excluded_ranks.items() if rank is not None}
        comparable = bool(raw_eligible) and raw_eligible == excluded_eligible
        raw_top = {key for key, rank in raw_ranks.items() if rank is not None and rank <= top_n}
        excluded_top = {key for key, rank in excluded_ranks.items()
                        if rank is not None and rank <= top_n}
        comparisons.append({**base, "month_start": month, "format_key": fmt,
                            "incident_ids": o["incident_ids"],
                            "raw_checkouts": o["raw_checkouts"],
                            "excluded_checkouts": o["excluded_checkouts"],
                            "kpi_status": ("COMPARABLE" if o["excluded_checkouts"] is not None
                                           else "NOT_COMPARABLE"),
                            "raw_ranked_books": len(raw_eligible),
                            "excluded_ranked_books": len(excluded_eligible),
                            "rank_status": "COMPARABLE" if comparable else "NOT_COMPARABLE",
                            "top_n": top_n,
                            "top_n_overlap": len(raw_top & excluded_top) if comparable else None,
                            "changed_rank_count": (sum(raw_ranks[k] != excluded_ranks[k]
                                                       for k in raw_eligible) if comparable else None)})
    return (registry, overview_rows, book_rows,
            sorted(comparisons, key=lambda r: (r["format_key"], r["month_start"])))


def _stored_rows(conn, version: str, trend: str, policy: str):
    book_columns = LEGACY_BOOK_COLUMNS if policy in LEGACY_POLICIES else BOOK_COLUMNS
    tables = (("ops.data_incidents", INCIDENT_COLUMNS, "incident_id"),
              ("ds.incident_overview", OVERVIEW_COLUMNS, "format_key,month_start"),
              ("ds.incident_books", book_columns, "book_record_key,month_start"),
              ("ds.incident_comparisons", COMPARISON_COLUMNS, "format_key,month_start"))
    result = []
    with conn.cursor(row_factory=dict_row) as cur:
        for table, columns, ordering in tables:
            cur.execute(f"SELECT {','.join(columns)} FROM {table} WHERE data_version=%s "
                        f"AND trend_rules_version=%s AND policy_version=%s ORDER BY {ordering}",
                        (version, trend, policy))
            result.append(cur.fetchall())
    return tuple(result)


def validate(conn, version: str, trend: str, policy: str) -> dict:
    _identity(version, trend, policy)
    run = conn.execute("""SELECT status,gold_output_sha256,trend_result_sha256,
        result_sha256,overview_count,book_count,comparison_count
        FROM ops.incident_runs WHERE data_version=%s AND trend_rules_version=%s
        AND policy_version=%s""", (version, trend, policy)).fetchone()
    if not run or run[0] != "SUCCEEDED":
        raise ValueError("incident run is not SUCCEEDED")
    if (run[1].strip(), run[2].strip()) != _source(conn, version, trend):
        raise ValueError("Gold or Trend digest differs from incident input")
    rows = _stored_rows(conn, version, trend, policy)
    digest = result_digest(*rows)
    if (len(rows[1]) != run[4] or len(rows[2]) != run[5]
            or len(rows[3]) != run[6] or digest != run[3].strip()):
        raise ValueError("persisted incident rows differ from result digest")
    return {"data_version": version, "trend_rules_version": trend,
            "policy_version": policy, "status": "SUCCEEDED", "result_sha256": digest,
            "incident_count": len(rows[0]), "overview_count": len(rows[1]),
            "book_count": len(rows[2]), "comparison_count": len(rows[3]),
            "flagged_overview_months": sum(bool(r["incident_ids"]) for r in rows[1]),
            "rank_not_comparable": sum(r["rank_status"] == "NOT_COMPARABLE"
                                       for r in rows[3])}


def _insert_rows(conn, table: str, columns: tuple[str, ...], rows: list[dict]) -> None:
    placeholders = ",".join(["%s"] * len(columns))
    query = f"INSERT INTO {table} ({','.join(columns)}) VALUES ({placeholders})"
    with conn.cursor() as cur:
        cur.executemany(query, [tuple(row[column] for column in columns) for row in rows])


def _promote(conn, version: str, trend: str, policy: str) -> bool:
    current = conn.execute("""SELECT p.data_version,t.rules_version
        FROM ops.current_publication p JOIN ops.current_trend_run t
        ON t.data_version=p.data_version WHERE p.id=1 AND t.id=1""").fetchone()
    if current is None or (current[0].strip(), current[1]) != (version, trend):
        return False
    conn.execute("""INSERT INTO ops.current_incident_run
        (id,data_version,trend_rules_version,policy_version) VALUES (1,%s,%s,%s)
        ON CONFLICT (id) DO UPDATE SET data_version=excluded.data_version,
        trend_rules_version=excluded.trend_rules_version,
        policy_version=excluded.policy_version,switched_at=now()""",
        (version, trend, policy))
    return True


def run(conn, *, version: str | None = None, config_path: Path = CONFIG) -> dict:
    config_bytes = config_path.read_bytes()
    policy, trend, top_n, incidents = load_policy(json.loads(config_bytes))
    config_hash, code_hash = sha256(config_bytes).hexdigest(), code_sha256()
    migrate(conn)
    if version is None:
        current = conn.execute("SELECT data_version FROM ops.current_publication WHERE id=1").fetchone()
        if current is None:
            raise ValueError("no current Gold publication")
        version = current[0].strip()
    _identity(version, trend, policy)
    lock = f"bookscope-incident:{version}:{trend}:{policy}"
    conn.execute("SELECT pg_advisory_lock(hashtextextended(%s,0))", (lock,))
    try:
        gold_hash, trend_hash = _source(conn, version, trend)
        trend_store.validate(conn, version, trend)
        existing = conn.execute("""SELECT status,gold_output_sha256,trend_result_sha256,
            config_sha256,code_sha256 FROM ops.incident_runs
            WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s""",
            (version, trend, policy)).fetchone()
        if existing and existing[0] == "SUCCEEDED":
            if tuple(v.strip() for v in existing[1:]) != (
                    gold_hash, trend_hash, config_hash, code_hash):
                raise ValueError("incident policy, code, or input changed; bump policy_version")
            report = validate(conn, version, trend, policy)
            with conn.transaction():
                report["current"] = _promote(conn, version, trend, policy)
            report["outcome"] = "REUSED"
            return report
        conn.execute("""INSERT INTO ops.incident_runs
            (data_version,trend_rules_version,policy_version,status,gold_output_sha256,
             trend_result_sha256,config_sha256,code_sha256)
            VALUES (%s,%s,%s,'RUNNING',%s,%s,%s,%s)
            ON CONFLICT (data_version,trend_rules_version,policy_version) DO UPDATE SET
            status='RUNNING',gold_output_sha256=excluded.gold_output_sha256,
            trend_result_sha256=excluded.trend_result_sha256,
            config_sha256=excluded.config_sha256,code_sha256=excluded.code_sha256,
            result_sha256=NULL,overview_count=NULL,book_count=NULL,
            comparison_count=NULL,error_text=NULL,started_at=now(),finished_at=NULL""",
            (version, trend, policy, gold_hash, trend_hash, config_hash, code_hash))
        try:
            with conn.transaction():
                rows = _compute(conn, version, trend, policy, top_n, incidents)
                digest = result_digest(*rows)
                for table, columns, items in zip(
                        ("ops.data_incidents", "ds.incident_overview", "ds.incident_books",
                         "ds.incident_comparisons"),
                        (INCIDENT_COLUMNS, OVERVIEW_COLUMNS, BOOK_COLUMNS, COMPARISON_COLUMNS), rows):
                    _insert_rows(conn, table, columns, items)
                stored = _stored_rows(conn, version, trend, policy)
                if tuple(map(len, stored)) != tuple(map(len, rows)) or result_digest(*stored) != digest:
                    raise ValueError("persisted incident result digest mismatch")
                conn.execute("""UPDATE ops.incident_runs SET status='SUCCEEDED',
                    result_sha256=%s,overview_count=%s,book_count=%s,
                    comparison_count=%s,finished_at=now()
                    WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s
                    AND status='RUNNING'""",
                    (digest, len(rows[1]), len(rows[2]), len(rows[3]), version, trend, policy))
                current = _promote(conn, version, trend, policy)
        except Exception as exc:
            conn.execute("""UPDATE ops.incident_runs SET status='FAILED',error_text=%s,
                finished_at=now() WHERE data_version=%s AND trend_rules_version=%s
                AND policy_version=%s""", (str(exc)[:4000], version, trend, policy))
            raise
        return {"data_version": version, "trend_rules_version": trend,
                "policy_version": policy, "outcome": "CREATED", "status": "SUCCEEDED",
                "current": current, "result_sha256": digest,
                "incident_count": len(rows[0]), "overview_count": len(rows[1]),
                "book_count": len(rows[2]), "comparison_count": len(rows[3]),
                "flagged_overview_months": sum(bool(r["incident_ids"]) for r in rows[1]),
                "rank_not_comparable": sum(r["rank_status"] == "NOT_COMPARABLE"
                                           for r in rows[3])}
    finally:
        conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s,0))", (lock,))


def replay(conn, *, version: str, config_path: Path = CONFIG) -> dict:
    config_bytes = config_path.read_bytes()
    policy, trend, top_n, incidents = load_policy(json.loads(config_bytes))
    migrate(conn)
    report = validate(conn, version, trend, policy)
    metadata = conn.execute("""SELECT config_sha256,code_sha256 FROM ops.incident_runs
        WHERE data_version=%s AND trend_rules_version=%s AND policy_version=%s""",
        (version, trend, policy)).fetchone()
    if (metadata[0].strip(), metadata[1].strip()) != (
            sha256(config_bytes).hexdigest(), code_sha256()):
        raise ValueError("incident config or code changed; cannot replay this policy")
    trend_store.validate(conn, version, trend)
    rows = _compute(conn, version, trend, policy, top_n, incidents)
    if (len(rows[1]) != report["overview_count"] or len(rows[2]) != report["book_count"]
            or len(rows[3]) != report["comparison_count"]
            or result_digest(*rows) != report["result_sha256"]):
        raise ValueError("incident replay differs from published result")
    return {**report, "outcome": "REPRODUCED"}


def status(conn) -> dict:
    migrate(conn)
    latest = conn.execute("""SELECT data_version,trend_rules_version,policy_version,
        status,started_at,finished_at,error_text,result_sha256
        FROM ops.incident_runs ORDER BY started_at DESC,data_version DESC LIMIT 1""").fetchone()
    current = conn.execute("""SELECT r.data_version,r.trend_rules_version,r.policy_version,
        r.result_sha256 FROM ops.current_incident_run c JOIN ops.incident_runs r
        USING (data_version,trend_rules_version,policy_version)
        JOIN ops.current_publication p ON p.data_version=c.data_version AND p.id=1
        JOIN ops.current_trend_run t ON t.data_version=c.data_version
          AND t.rules_version=c.trend_rules_version AND t.id=1
        WHERE c.id=1 AND r.status='SUCCEEDED'""").fetchone()
    def report(row):
        return ({"data_version": row[0].strip(), "trend_rules_version": row[1],
                 "policy_version": row[2], "status": row[3], "started_at": row[4],
                 "finished_at": row[5], "error": row[6],
                 "result_sha256": row[7].strip() if row[7] else None} if row else None)
    return {"latest_run": report(latest),
            "current": ({"data_version": current[0].strip(),
                         "trend_rules_version": current[1],
                         "policy_version": current[2],
                         "result_sha256": current[3].strip()} if current else None)}


def compare(conn, month: date, format_key: str, mode: str = "FLAGGED") -> dict:
    if mode not in ("RAW", "FLAGGED", "EXCLUDED"):
        raise ValueError("mode must be RAW, FLAGGED, or EXCLUDED")
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("""SELECT o.*,g.metric_status->>'mom_change' AS raw_mom_status,
            c.kpi_status,c.raw_ranked_books,c.excluded_ranked_books,
            c.rank_status,c.top_n,c.top_n_overlap,c.changed_rank_count
            FROM ds.current_incident_overview o
            JOIN ds.current_incident_comparisons c USING
              (data_version,trend_rules_version,policy_version,month_start,format_key)
            JOIN gold.monthly_overview g ON g.data_version=o.data_version
              AND g.scope_id=o.scope_id AND g.month_start=o.month_start
              AND g.format_key=o.format_key
            WHERE o.month_start=%s AND o.format_key=%s""", (month, format_key))
        row = cur.fetchone()
    if not row:
        raise ValueError("no current incident result for month and format")
    prefix = "excluded" if mode == "EXCLUDED" else "raw"
    return {"data_version": row["data_version"].strip(),
            "trend_rules_version": row["trend_rules_version"],
            "policy_version": row["policy_version"],
            "month_start": month, "format_key": format_key, "mode": mode,
            "incident_ids": row["incident_ids"] if mode != "RAW" else [],
            "checkouts": row[f"{prefix}_checkouts"],
            "mom": row[f"{prefix}_mom"],
            "mom_status": (row["excluded_mom_status"] if mode == "EXCLUDED"
                           else row["raw_mom_status"]),
            "rolling_3m_sum": row[f"{prefix}_rolling_3m_sum"],
            "trend_label": row[f"{prefix}_trend_label"],
            "anomaly_status": row[f"{prefix}_anomaly_status"],
            "ranked_books": row[f"{prefix}_ranked_books"],
            "kpi_status": row["kpi_status"],
            "rank_status": row["rank_status"],
            "top_n_overlap": row["top_n_overlap"],
            "changed_rank_count": row["changed_rank_count"]}
