"""Bounded, version-pinned queries for the four dashboard pages."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from uuid import UUID

from psycopg.rows import dict_row

from modules.bronze_loading import connect_database
from modules.periods import OVERVIEW, SELECTED as DETAIL


@dataclass(frozen=True)
class Publication:
    data_version: str
    current_gold: str
    dq_run_id: UUID
    published_at: datetime
    trend: str | None = None
    incident: str | None = None
    score: str | None = None
    waiting_for_decision: bool = False
    detail_scope: str = DETAIL

    @property
    def decision_key(self):
        return self.data_version, self.trend, self.incident, self.score


@contextmanager
def reader():
    with connect_database() as conn, conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        cur.execute("SET LOCAL statement_timeout = '5s'")
        yield cur


def publication() -> Publication | None:
    with reader() as cur:
        return resolve_publication(cur)


def resolve_publication(cur) -> Publication | None:
    """Keep a Decision fallback only within the same cohort calendar."""
    relations = cur.execute("""SELECT to_regclass('ops.current_publication') AS gold,
        to_regclass('ops.current_trend_run') AS trend,
        to_regclass('ops.current_incident_run') AS incident,
        to_regclass('ops.current_decision_run') AS decision""").fetchone()
    if relations["gold"] is None:
        return None
    gold = cur.execute("""SELECT p.data_version,p.dq_run_id,p.published_at,p.output_sha256,
        (SELECT DISTINCT scope_id FROM ops.publication_snapshots
         WHERE data_version=p.data_version AND stream='book_details') AS detail_scope
        FROM ops.current_publication c JOIN ops.data_publications p USING (data_version)
        WHERE c.id=1 AND p.status='PUBLISHED'""").fetchone()
    if gold is None:
        return None
    if gold["detail_scope"] != DETAIL:
        return Publication(gold["data_version"], gold["data_version"], gold["dq_run_id"],
                           gold["published_at"], detail_scope=gold["detail_scope"])
    if all(relations[name] for name in ("trend", "incident", "decision")):
        complete = cur.execute("""SELECT d.data_version,p.dq_run_id,p.published_at,
                d.trend_rules_version AS trend,d.incident_policy_version AS incident,
                d.score_version AS score,
                NOT EXISTS (
                    SELECT 1 FROM ops.current_publication g
                    JOIN ops.current_trend_run t ON t.id=1 AND t.data_version=g.data_version
                    JOIN ops.current_incident_run i ON i.id=1 AND i.data_version=t.data_version
                        AND i.trend_rules_version=t.rules_version
                    WHERE g.id=1 AND (g.data_version,t.rules_version,i.policy_version)=
                        (d.data_version,d.trend_rules_version,d.incident_policy_version)
                ) AS waiting_for_decision
            FROM ops.current_decision_run c
            JOIN ops.decision_runs d USING
                (data_version,trend_rules_version,incident_policy_version,score_version)
            JOIN ops.data_publications p USING (data_version)
            JOIN ops.trend_runs t ON t.data_version=d.data_version
                AND t.rules_version=d.trend_rules_version
            JOIN ops.incident_runs i ON i.data_version=d.data_version
                AND (i.trend_rules_version,i.policy_version)=
                    (d.trend_rules_version,d.incident_policy_version)
            WHERE c.id=1 AND d.status='SUCCEEDED' AND p.status='PUBLISHED'
                AND t.status='SUCCEEDED' AND i.status='SUCCEEDED'
                AND p.output_sha256=t.gold_output_sha256 AND p.output_sha256=i.gold_output_sha256
                AND p.output_sha256=d.gold_output_sha256 AND t.result_sha256=i.trend_result_sha256
                AND t.result_sha256=d.trend_result_sha256 AND i.result_sha256=d.incident_result_sha256
                AND (SELECT array_agg(month_start ORDER BY month_start) FROM ops.publication_snapshots
                     WHERE data_version=d.data_version AND stream='book_details')
                  = (SELECT array_agg(month_start ORDER BY month_start) FROM ops.publication_snapshots
                     WHERE data_version=%s AND stream='book_details')
        """, (gold["data_version"],)).fetchone()
        if complete:
            return Publication(current_gold=gold["data_version"], **complete)

    version = gold["data_version"]
    trend = cur.execute("""SELECT r.rules_version,r.result_sha256 FROM ops.current_trend_run c
        JOIN ops.trend_runs r USING (data_version,rules_version)
        WHERE c.id=1 AND r.status='SUCCEEDED' AND r.data_version=%s AND r.gold_output_sha256=%s
        """, (version, gold["output_sha256"])).fetchone() if relations["trend"] else None
    incident = cur.execute("""SELECT r.policy_version FROM ops.current_incident_run c
        JOIN ops.incident_runs r USING (data_version,trend_rules_version,policy_version)
        WHERE c.id=1 AND r.status='SUCCEEDED' AND r.data_version=%s AND r.trend_rules_version=%s
          AND r.gold_output_sha256=%s AND r.trend_result_sha256=%s
        """, (version, trend["rules_version"], gold["output_sha256"],
              trend["result_sha256"])).fetchone() if trend and relations["incident"] else None
    return Publication(version, version, gold["dq_run_id"], gold["published_at"],
                       trend["rules_version"] if trend else None,
                       incident["policy_version"] if incident else None)


def calendar(pin: Publication, *, decision: bool = False) -> list[date]:
    with reader() as cur:
        if decision:
            rows = cur.execute("""SELECT DISTINCT evaluation_month AS month_start
                FROM ds.decision_scores WHERE
                (data_version,trend_rules_version,incident_policy_version,score_version)=(%s,%s,%s,%s)
                ORDER BY month_start DESC""", pin.decision_key)
        else:
            rows = cur.execute("""SELECT DISTINCT month_start FROM gold.monthly_overview
                WHERE data_version=%s AND scope_id=%s ORDER BY month_start DESC""",
                               (pin.data_version, OVERVIEW))
        return [row["month_start"] for row in rows]


def overview(pin: Publication) -> list[dict]:
    with reader() as cur:
        return cur.execute("""SELECT month_start,format_key,checkouts,mom_change,yoy_change,
                metric_status,source_snapshot_id
            FROM gold.monthly_overview WHERE data_version=%s AND scope_id=%s
            ORDER BY month_start,format_key""", (pin.data_version, OVERVIEW)).fetchall()


def cohort_summary(pin: Publication, month: date, format_key: str) -> dict | None:
    with reader() as cur:
        return cur.execute("""SELECT active_book_records,cohort_coverage
            FROM gold.monthly_overview
            WHERE data_version=%s AND scope_id=%s AND month_start=%s AND format_key=%s
        """, (pin.data_version, OVERVIEW, month, format_key)).fetchone()


def incidents(pin: Publication) -> list[dict]:
    if not pin.incident:
        return []
    with reader() as cur:
        return cur.execute("""SELECT incident_id,event_date,start_month,end_month,context_formats,
                excluded_formats,evidence_note,source_urls FROM ops.data_incidents
            WHERE (data_version,trend_rules_version,policy_version)=(%s,%s,%s)
            ORDER BY event_date""", pin.decision_key[:3]).fetchall()


def rankings(pin: Publication, month: date, format_key: str, metric: str,
             search: str = "") -> list[dict]:
    column = {"volume": "rolling_3m_sum", "growth": "book_growth_3m"}[metric]
    with reader() as cur:
        return cur.execute(f"""WITH ranked AS (
            SELECT f.book_record_key,f.checkouts,f.rolling_3m_sum,f.book_growth_3m,
                f.metric_status,CASE WHEN f.{column} IS NOT NULL THEN
                    rank() OVER (ORDER BY f.{column} DESC NULLS LAST) END AS rank
            FROM gold.book_monthly_features f
            WHERE f.data_version=%s AND f.month_start=%s AND f.format_key=%s
        ) SELECT r.*,b.title_display,b.creator_raw,b.checkouttype_raw
          FROM ranked r JOIN gold.dim_book_record b USING (book_record_key)
          WHERE (r.rank IS NOT NULL OR %s <> '')
            AND (strpos(lower(b.title_display),lower(%s))>0 OR
                 strpos(lower(coalesce(b.creator_raw,'')),lower(%s))>0)
          ORDER BY r.rank NULLS LAST,b.title_display,r.book_record_key LIMIT 50
        """, (pin.data_version, month, format_key, search, search, search)).fetchall()


def book_history(pin: Publication, book_key: str, end: date, window: int) -> list[dict]:
    with reader() as cur:
        trend_select = ",t.trend_label,t.anomaly_status" if pin.trend else ""
        trend_join = """LEFT JOIN ds.book_trends t ON t.data_version=f.data_version
            AND t.rules_version=%s AND t.book_record_key=f.book_record_key
            AND t.month_start=f.month_start AND t.format_key=f.format_key""" if pin.trend else ""
        params = (pin.trend,) if pin.trend else ()
        return cur.execute(f"""SELECT f.month_start,f.checkouts,f.observed,f.rolling_3m_sum,
              f.book_growth_3m,s.source_record_count,s.source_snapshot_id{trend_select}
            FROM gold.book_monthly_features f
            LEFT JOIN gold.book_monthly_stats s ON s.data_version=f.data_version
                AND s.book_record_key=f.book_record_key AND s.month_start=f.month_start
                AND s.format_key=f.format_key AND s.scope_id=%s
            {trend_join}
            WHERE f.data_version=%s AND f.book_record_key=%s AND f.month_start<=%s
            ORDER BY f.month_start DESC LIMIT %s
        """, (pin.detail_scope, *params, pin.data_version, book_key, end, window)).fetchall()[::-1]


DECISION_FILTER = "(s.data_version,s.trend_rules_version,s.incident_policy_version,s.score_version)=(%s,%s,%s,%s)"


def decision_candidates(pin: Publication, month: date, format_key: str,
                        mode: str, k: int, search: str) -> tuple[list[dict], list[dict]]:
    with reader() as cur:
        filters = (f"{DECISION_FILTER} AND s.evaluation_month=%s "
                   "AND s.format_key=%s AND s.incident_mode=%s")
        params = (*pin.decision_key, month, format_key, mode)
        counts = cur.execute(f"""SELECT reliability_status,count(*) AS records
            FROM ds.decision_scores s WHERE {filters}
            GROUP BY reliability_status ORDER BY records DESC,reliability_status""", params).fetchall()
        rows = cur.execute(f"""SELECT s.book_record_key,s.rank,s.score,s.reliability_status,
                    s.summary_metrics,b.title_display,b.creator_raw,b.checkouttype_raw
            FROM ds.decision_scores s JOIN gold.dim_book_record b USING (book_record_key)
            WHERE {filters} AND (
                (%s = '' AND s.rank<=%s) OR (%s <> '' AND
                    (strpos(lower(b.title_display),lower(%s))>0 OR
                     strpos(lower(coalesce(b.creator_raw,'')),lower(%s))>0)))
            ORDER BY s.rank NULLS LAST,b.title_display,s.book_record_key
        """, (*params, search, k, search, search, search)).fetchall()
        return counts, rows


def decision_evidence(pin: Publication, month: date, book_key: str) -> list[dict]:
    with reader() as cur:
        return cur.execute(f"""SELECT s.incident_mode,s.score,s.rank,s.component_scores,s.evidence_window,
                s.summary_metrics,s.reliability_status,s.context_months,s.excluded_months,
                s.reason_codes,s.limitation_codes
            FROM ds.decision_scores s WHERE {DECISION_FILTER}
                AND s.evaluation_month=%s AND s.book_record_key=%s ORDER BY incident_mode
        """, (*pin.decision_key, month, book_key)).fetchall()


def reliability(pin: Publication) -> dict:
    with reader() as cur:
        dq_runs = cur.execute("""SELECT run_id,status,finished_at,result_count,warning_count,
                block_count,contract_version,dq_version FROM ops.dq_runs
            WHERE run_id=%s OR run_id=(SELECT run_id FROM ops.dq_runs ORDER BY finished_at DESC,run_id DESC LIMIT 1)
            ORDER BY finished_at DESC,run_id DESC""", (pin.dq_run_id,)).fetchall()
        gate = cur.execute("""SELECT status,matched_period_scopes,expected_period_scopes,
                source_state_matches FROM ops.dq_gate""").fetchone()
        snapshots = cur.execute("""SELECT s.month_start,s.stream,s.scope_id,s.snapshot_id,
                s.manifest_sha256,r.extracted_at,r.completed_at
            FROM ops.publication_snapshots s JOIN ops.data_snapshots r USING (snapshot_id)
            WHERE s.data_version=%s ORDER BY s.month_start DESC,s.stream""", (pin.data_version,)).fetchall()
        steps_available = cur.execute("SELECT to_regclass('ops.pipeline_run_steps') AS steps").fetchone()["steps"]
        steps = cur.execute("""SELECT run_id,step_name,status,started_at,finished_at,elapsed_seconds,
                result_json->>'data_version' AS data_version,error_json
            FROM ops.pipeline_run_steps WHERE run_id IN (
                SELECT run_id FROM ops.pipeline_runs ORDER BY started_at DESC,run_id DESC LIMIT 20)
            ORDER BY started_at NULLS LAST,step_name""").fetchall() if steps_available else []
        runs = cur.execute("""SELECT run_id,operation,status,started_at,finished_at
            FROM ops.pipeline_runs ORDER BY started_at DESC,run_id DESC LIMIT 20""").fetchall()
        return {"dq_runs": dq_runs, "gate": gate, "snapshots": snapshots, "steps": steps, "runs": runs}


def dq_results(run_id: UUID, month: date | None, severity: str) -> tuple[list[dict], list[dict]]:
    with reader() as cur:
        rows = cur.execute("""SELECT metric_code,stream,month_start,format_key,snapshot_id,
                severity,status,expected_value,observed_value,
                coalesce(details->>'field',CASE WHEN left(metric_code,8)='MISSING_'
                    THEN lower(substr(metric_code,9)) END) AS field,
                (details->>'rate_percent')::numeric AS rate_percent
            FROM ops.dq_results WHERE run_id=%s AND (%s::date IS NULL OR month_start=%s)
                AND (%s = '' OR severity=%s)
            ORDER BY (status='BLOCK') DESC,(status='WARN') DESC,result_no LIMIT 200
        """, (run_id, month, month, severity, severity)).fetchall()
        failures = cur.execute("""SELECT q.month_start,q.stream,q.scope_id,q.snapshot_id,
                q.source_row_number,q.rule_code,q.observed_value
            FROM silver.quarantine_records q
            JOIN ops.dq_runs d ON d.run_id=%s AND q.contract_version=d.contract_version
                  AND q.mapping_version=d.mapping_version
            WHERE (%s::date IS NULL OR q.month_start=%s) AND EXISTS (
                SELECT 1 FROM ops.dq_results r WHERE r.run_id=d.run_id
                    AND r.metric_code='SNAPSHOT_SELECTION' AND r.snapshot_id=q.snapshot_id)
            ORDER BY q.month_start DESC,q.snapshot_id,q.source_row_number,q.rule_code LIMIT 100
        """, (run_id, month, month)).fetchall()
        return rows, failures
