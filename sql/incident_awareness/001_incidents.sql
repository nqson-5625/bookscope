CREATE SCHEMA IF NOT EXISTS ds;

CREATE TABLE IF NOT EXISTS ops.incident_runs (
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    policy_version text NOT NULL CHECK (length(trim(policy_version)) > 0),
    status text NOT NULL CHECK (status IN ('RUNNING','SUCCEEDED','FAILED')),
    gold_output_sha256 char(64) NOT NULL CHECK (gold_output_sha256 ~ '^[0-9a-f]{64}$'),
    trend_result_sha256 char(64) NOT NULL CHECK (trend_result_sha256 ~ '^[0-9a-f]{64}$'),
    config_sha256 char(64) NOT NULL CHECK (config_sha256 ~ '^[0-9a-f]{64}$'),
    code_sha256 char(64) NOT NULL CHECK (code_sha256 ~ '^[0-9a-f]{64}$'),
    result_sha256 char(64) CHECK (result_sha256 ~ '^[0-9a-f]{64}$'),
    overview_count integer CHECK (overview_count >= 0),
    book_count integer CHECK (book_count >= 0),
    comparison_count integer CHECK (comparison_count >= 0),
    error_text text,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY (data_version,trend_rules_version,policy_version),
    FOREIGN KEY (data_version,trend_rules_version)
        REFERENCES ops.trend_runs(data_version,rules_version),
    CHECK (status <> 'SUCCEEDED' OR
           (result_sha256 IS NOT NULL AND overview_count IS NOT NULL
            AND book_count IS NOT NULL AND comparison_count IS NOT NULL
            AND finished_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS ops.data_incidents (
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    policy_version text NOT NULL,
    incident_id text NOT NULL CHECK (length(trim(incident_id)) > 0),
    event_date date NOT NULL,
    start_month date NOT NULL,
    end_month date NOT NULL,
    context_formats text[] NOT NULL,
    excluded_formats text[] NOT NULL,
    evidence_note text NOT NULL,
    source_urls text[] NOT NULL,
    PRIMARY KEY (data_version,trend_rules_version,policy_version,incident_id),
    FOREIGN KEY (data_version,trend_rules_version,policy_version)
        REFERENCES ops.incident_runs(data_version,trend_rules_version,policy_version),
    CHECK (start_month <= end_month),
    CHECK (array_length(context_formats,1) > 0),
    CHECK (array_length(source_urls,1) > 0)
);

CREATE TABLE IF NOT EXISTS ds.incident_overview (
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    policy_version text NOT NULL,
    scope_id text NOT NULL DEFAULT 'ALL_ELIGIBLE_AGG'
        CHECK (scope_id = 'ALL_ELIGIBLE_AGG'),
    month_start date NOT NULL,
    format_key text NOT NULL,
    incident_ids text[] NOT NULL,
    excluded boolean NOT NULL,
    raw_checkouts bigint NOT NULL CHECK (raw_checkouts >= 0),
    raw_mom numeric,
    raw_rolling_3m_sum bigint,
    raw_trend_label text NOT NULL,
    raw_anomaly_status text NOT NULL,
    excluded_checkouts bigint CHECK (excluded_checkouts >= 0),
    excluded_mom numeric,
    excluded_mom_status text NOT NULL,
    excluded_yoy numeric,
    excluded_yoy_status text NOT NULL,
    excluded_rolling_3m_sum bigint,
    excluded_growth_3m numeric,
    excluded_growth_status text NOT NULL,
    excluded_trend_label text NOT NULL,
    excluded_anomaly_status text NOT NULL,
    PRIMARY KEY (data_version,trend_rules_version,policy_version,month_start,format_key),
    FOREIGN KEY (data_version,trend_rules_version,policy_version)
        REFERENCES ops.incident_runs(data_version,trend_rules_version,policy_version),
    FOREIGN KEY (data_version,scope_id,month_start,format_key)
        REFERENCES gold.monthly_overview(data_version,scope_id,month_start,format_key),
    CHECK (excluded = (excluded_checkouts IS NULL))
);

CREATE TABLE IF NOT EXISTS ds.incident_books (
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    policy_version text NOT NULL,
    scope_id text NOT NULL DEFAULT 'SELECTED_DETAIL'
        CHECK (scope_id = 'SELECTED_DETAIL'),
    book_record_key char(64) NOT NULL,
    month_start date NOT NULL,
    format_key text NOT NULL,
    incident_ids text[] NOT NULL,
    excluded boolean NOT NULL,
    raw_checkouts bigint CHECK (raw_checkouts >= 0),
    raw_rolling_3m_sum bigint,
    raw_rank integer CHECK (raw_rank > 0),
    raw_trend_label text NOT NULL,
    raw_anomaly_status text NOT NULL,
    excluded_checkouts bigint CHECK (excluded_checkouts >= 0),
    excluded_mom numeric,
    excluded_mom_status text,
    excluded_yoy numeric,
    excluded_yoy_status text,
    excluded_rolling_3m_sum bigint,
    excluded_rank integer CHECK (excluded_rank > 0),
    excluded_growth_3m numeric,
    excluded_growth_status text NOT NULL,
    excluded_trend_label text NOT NULL,
    excluded_anomaly_status text NOT NULL,
    PRIMARY KEY (data_version,trend_rules_version,policy_version,book_record_key,month_start),
    FOREIGN KEY (data_version,trend_rules_version,policy_version)
        REFERENCES ops.incident_runs(data_version,trend_rules_version,policy_version),
    FOREIGN KEY (data_version,book_record_key,month_start)
        REFERENCES gold.book_monthly_features(data_version,book_record_key,month_start),
    CHECK (NOT excluded OR excluded_checkouts IS NULL)
);

ALTER TABLE ds.incident_books ADD COLUMN IF NOT EXISTS excluded_mom numeric;
ALTER TABLE ds.incident_books ADD COLUMN IF NOT EXISTS excluded_mom_status text;
ALTER TABLE ds.incident_books ADD COLUMN IF NOT EXISTS excluded_yoy numeric;
ALTER TABLE ds.incident_books ADD COLUMN IF NOT EXISTS excluded_yoy_status text;

CREATE TABLE IF NOT EXISTS ds.incident_comparisons (
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    policy_version text NOT NULL,
    month_start date NOT NULL,
    format_key text NOT NULL,
    incident_ids text[] NOT NULL,
    raw_checkouts bigint NOT NULL,
    excluded_checkouts bigint,
    kpi_status text NOT NULL CHECK (kpi_status IN ('COMPARABLE','NOT_COMPARABLE')),
    raw_ranked_books integer NOT NULL CHECK (raw_ranked_books >= 0),
    excluded_ranked_books integer NOT NULL CHECK (excluded_ranked_books >= 0),
    rank_status text NOT NULL CHECK (rank_status IN ('COMPARABLE','NOT_COMPARABLE')),
    top_n integer NOT NULL CHECK (top_n > 0),
    top_n_overlap integer CHECK (top_n_overlap >= 0),
    changed_rank_count integer CHECK (changed_rank_count >= 0),
    PRIMARY KEY (data_version,trend_rules_version,policy_version,month_start,format_key),
    FOREIGN KEY (data_version,trend_rules_version,policy_version,month_start,format_key)
        REFERENCES ds.incident_overview(data_version,trend_rules_version,policy_version,month_start,format_key)
);

CREATE TABLE IF NOT EXISTS ops.current_incident_run (
    id integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    policy_version text NOT NULL,
    switched_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (data_version,trend_rules_version,policy_version)
        REFERENCES ops.incident_runs(data_version,trend_rules_version,policy_version)
);

CREATE OR REPLACE VIEW ds.current_incident_overview AS
SELECT d.* FROM ds.incident_overview d
JOIN ops.current_incident_run r USING (data_version,trend_rules_version,policy_version)
JOIN ops.current_publication p ON p.data_version=r.data_version AND p.id=1
JOIN ops.current_trend_run t ON t.data_version=r.data_version
    AND t.rules_version=r.trend_rules_version AND t.id=1
WHERE r.id=1;

CREATE OR REPLACE VIEW ds.current_incident_books AS
SELECT d.* FROM ds.incident_books d
JOIN ops.current_incident_run r USING (data_version,trend_rules_version,policy_version)
JOIN ops.current_publication p ON p.data_version=r.data_version AND p.id=1
JOIN ops.current_trend_run t ON t.data_version=r.data_version
    AND t.rules_version=r.trend_rules_version AND t.id=1
WHERE r.id=1;

CREATE OR REPLACE VIEW ds.current_incident_comparisons AS
SELECT d.* FROM ds.incident_comparisons d
JOIN ops.current_incident_run r USING (data_version,trend_rules_version,policy_version)
JOIN ops.current_publication p ON p.data_version=r.data_version AND p.id=1
JOIN ops.current_trend_run t ON t.data_version=r.data_version
    AND t.rules_version=r.trend_rules_version AND t.id=1
WHERE r.id=1;

CREATE INDEX IF NOT EXISTS ds_incident_books_month_idx ON ds.incident_books
    (data_version,trend_rules_version,policy_version,month_start,format_key);

CREATE OR REPLACE FUNCTION ops.protect_incident_rows() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE run_status text;
BEGIN
    IF TG_OP = 'UPDATE' AND
       (OLD.data_version,OLD.trend_rules_version,OLD.policy_version) IS DISTINCT FROM
       (NEW.data_version,NEW.trend_rules_version,NEW.policy_version) THEN
        RAISE EXCEPTION 'Incident result identity cannot be changed';
    END IF;
    SELECT status INTO run_status FROM ops.incident_runs
    WHERE data_version=CASE WHEN TG_OP='INSERT' THEN NEW.data_version ELSE OLD.data_version END
      AND trend_rules_version=CASE WHEN TG_OP='INSERT' THEN NEW.trend_rules_version ELSE OLD.trend_rules_version END
      AND policy_version=CASE WHEN TG_OP='INSERT' THEN NEW.policy_version ELSE OLD.policy_version END
    FOR SHARE;
    IF run_status='SUCCEEDED' THEN
        RAISE EXCEPTION 'Succeeded incident results are immutable';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION ops.protect_incident_truncate() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Incident result storage cannot be truncated';
END;
$$;

CREATE OR REPLACE TRIGGER protect_incident_rows BEFORE INSERT OR UPDATE OR DELETE
ON ops.data_incidents FOR EACH ROW EXECUTE FUNCTION ops.protect_incident_rows();
CREATE OR REPLACE TRIGGER protect_incident_rows BEFORE INSERT OR UPDATE OR DELETE
ON ds.incident_overview FOR EACH ROW EXECUTE FUNCTION ops.protect_incident_rows();
CREATE OR REPLACE TRIGGER protect_incident_rows BEFORE INSERT OR UPDATE OR DELETE
ON ds.incident_books FOR EACH ROW EXECUTE FUNCTION ops.protect_incident_rows();
CREATE OR REPLACE TRIGGER protect_incident_rows BEFORE INSERT OR UPDATE OR DELETE
ON ds.incident_comparisons FOR EACH ROW EXECUTE FUNCTION ops.protect_incident_rows();
CREATE OR REPLACE TRIGGER protect_incident_truncate BEFORE TRUNCATE
ON ops.data_incidents FOR EACH STATEMENT EXECUTE FUNCTION ops.protect_incident_truncate();
CREATE OR REPLACE TRIGGER protect_incident_truncate BEFORE TRUNCATE
ON ds.incident_overview FOR EACH STATEMENT EXECUTE FUNCTION ops.protect_incident_truncate();
CREATE OR REPLACE TRIGGER protect_incident_truncate BEFORE TRUNCATE
ON ds.incident_books FOR EACH STATEMENT EXECUTE FUNCTION ops.protect_incident_truncate();
CREATE OR REPLACE TRIGGER protect_incident_truncate BEFORE TRUNCATE
ON ds.incident_comparisons FOR EACH STATEMENT EXECUTE FUNCTION ops.protect_incident_truncate();

CREATE OR REPLACE FUNCTION ops.protect_incident_run() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status='SUCCEEDED' THEN
        RAISE EXCEPTION 'Succeeded incident run metadata is immutable';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER protect_incident_run BEFORE UPDATE OR DELETE
ON ops.incident_runs FOR EACH ROW EXECUTE FUNCTION ops.protect_incident_run();

CREATE OR REPLACE FUNCTION ops.require_current_incident_run() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM ops.incident_runs r
        JOIN ops.current_publication p ON p.data_version=r.data_version AND p.id=1
        JOIN ops.current_trend_run t ON t.data_version=r.data_version
             AND t.rules_version=r.trend_rules_version AND t.id=1
        WHERE r.data_version=NEW.data_version
          AND r.trend_rules_version=NEW.trend_rules_version
          AND r.policy_version=NEW.policy_version AND r.status='SUCCEEDED'
    ) THEN
        RAISE EXCEPTION 'Current incident pointer requires successful current Gold and Trend';
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER require_current_incident_run BEFORE INSERT OR UPDATE
ON ops.current_incident_run FOR EACH ROW EXECUTE FUNCTION ops.require_current_incident_run();
