CREATE SCHEMA IF NOT EXISTS ds;

CREATE TABLE IF NOT EXISTS ops.trend_runs (
    data_version char(64) NOT NULL REFERENCES ops.data_publications(data_version),
    rules_version text NOT NULL CHECK (length(trim(rules_version)) > 0),
    status text NOT NULL CHECK (status IN ('RUNNING','SUCCEEDED','FAILED')),
    gold_output_sha256 char(64) NOT NULL CHECK (gold_output_sha256 ~ '^[0-9a-f]{64}$'),
    config_sha256 char(64) NOT NULL CHECK (config_sha256 ~ '^[0-9a-f]{64}$'),
    code_sha256 char(64) NOT NULL CHECK (code_sha256 ~ '^[0-9a-f]{64}$'),
    result_sha256 char(64) CHECK (result_sha256 ~ '^[0-9a-f]{64}$'),
    overview_count integer CHECK (overview_count >= 0),
    book_count integer CHECK (book_count >= 0),
    error_text text,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY (data_version,rules_version),
    CHECK (status <> 'SUCCEEDED' OR
           (result_sha256 IS NOT NULL AND overview_count IS NOT NULL
            AND book_count IS NOT NULL AND finished_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS ds.overview_trends (
    data_version char(64) NOT NULL,
    rules_version text NOT NULL,
    scope_id text NOT NULL DEFAULT 'ALL_ELIGIBLE_AGG'
        CHECK (scope_id = 'ALL_ELIGIBLE_AGG'),
    month_start date NOT NULL,
    format_key text NOT NULL,
    checkouts bigint NOT NULL CHECK (checkouts >= 0),
    growth_3m numeric,
    growth_status text NOT NULL,
    trend_label text NOT NULL,
    history_months smallint NOT NULL CHECK (history_months >= 0),
    baseline_median numeric,
    baseline_mad numeric,
    robust_z numeric,
    anomaly_status text NOT NULL,
    PRIMARY KEY (data_version,rules_version,scope_id,month_start,format_key),
    FOREIGN KEY (data_version,rules_version)
        REFERENCES ops.trend_runs(data_version,rules_version),
    FOREIGN KEY (data_version,scope_id,month_start,format_key)
        REFERENCES gold.monthly_overview(data_version,scope_id,month_start,format_key)
);

CREATE TABLE IF NOT EXISTS ds.book_trends (
    data_version char(64) NOT NULL,
    rules_version text NOT NULL,
    scope_id text NOT NULL DEFAULT 'SELECTED_DETAIL'
        CHECK (scope_id = 'SELECTED_DETAIL'),
    book_record_key char(64) NOT NULL,
    month_start date NOT NULL,
    format_key text NOT NULL,
    observed boolean NOT NULL,
    checkouts bigint CHECK (checkouts >= 0),
    growth_3m numeric,
    growth_status text NOT NULL,
    trend_label text NOT NULL,
    history_months smallint NOT NULL CHECK (history_months >= 0),
    baseline_median numeric,
    baseline_mad numeric,
    robust_z numeric,
    anomaly_status text NOT NULL,
    PRIMARY KEY (data_version,rules_version,book_record_key,month_start),
    FOREIGN KEY (data_version,rules_version)
        REFERENCES ops.trend_runs(data_version,rules_version),
    FOREIGN KEY (data_version,book_record_key,month_start)
        REFERENCES gold.book_monthly_features(data_version,book_record_key,month_start),
    CHECK (observed = (checkouts IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS ops.current_trend_run (
    id integer PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    data_version char(64) NOT NULL,
    rules_version text NOT NULL,
    switched_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (data_version,rules_version)
        REFERENCES ops.trend_runs(data_version,rules_version)
);

CREATE OR REPLACE VIEW ds.current_overview_trends AS
SELECT t.* FROM ds.overview_trends AS t
JOIN ops.current_trend_run AS r
  ON r.data_version = t.data_version AND r.rules_version = t.rules_version
JOIN ops.current_publication AS p ON p.data_version = r.data_version
WHERE r.id = 1 AND p.id = 1;

CREATE OR REPLACE VIEW ds.current_book_trends AS
SELECT t.* FROM ds.book_trends AS t
JOIN ops.current_trend_run AS r
  ON r.data_version = t.data_version AND r.rules_version = t.rules_version
JOIN ops.current_publication AS p ON p.data_version = r.data_version
WHERE r.id = 1 AND p.id = 1;

CREATE INDEX IF NOT EXISTS ds_book_trends_month_idx
    ON ds.book_trends(data_version,rules_version,month_start,format_key);

CREATE OR REPLACE FUNCTION ops.protect_succeeded_trend_rows() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE run_status text;
BEGIN
    IF TG_OP = 'UPDATE' AND
       (OLD.data_version,OLD.rules_version) IS DISTINCT FROM
       (NEW.data_version,NEW.rules_version) THEN
        RAISE EXCEPTION 'Trend result identity cannot be changed';
    END IF;
    SELECT status INTO run_status FROM ops.trend_runs
    WHERE data_version = CASE WHEN TG_OP = 'INSERT' THEN NEW.data_version ELSE OLD.data_version END
      AND rules_version = CASE WHEN TG_OP = 'INSERT' THEN NEW.rules_version ELSE OLD.rules_version END
    FOR SHARE;
    IF run_status = 'SUCCEEDED' THEN
        RAISE EXCEPTION 'Succeeded trend results are immutable';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION ops.protect_trend_truncate() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Trend result storage cannot be truncated';
END;
$$;

CREATE OR REPLACE TRIGGER protect_succeeded_trend_rows
BEFORE INSERT OR UPDATE OR DELETE ON ds.overview_trends
FOR EACH ROW EXECUTE FUNCTION ops.protect_succeeded_trend_rows();
CREATE OR REPLACE TRIGGER protect_succeeded_trend_rows
BEFORE INSERT OR UPDATE OR DELETE ON ds.book_trends
FOR EACH ROW EXECUTE FUNCTION ops.protect_succeeded_trend_rows();
CREATE OR REPLACE TRIGGER protect_trend_truncate
BEFORE TRUNCATE ON ds.overview_trends
FOR EACH STATEMENT EXECUTE FUNCTION ops.protect_trend_truncate();
CREATE OR REPLACE TRIGGER protect_trend_truncate
BEFORE TRUNCATE ON ds.book_trends
FOR EACH STATEMENT EXECUTE FUNCTION ops.protect_trend_truncate();

CREATE OR REPLACE FUNCTION ops.protect_succeeded_trend_run() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status = 'SUCCEEDED' THEN
        RAISE EXCEPTION 'Succeeded trend run metadata is immutable';
    END IF;
    IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER protect_succeeded_trend_run
BEFORE UPDATE OR DELETE ON ops.trend_runs
FOR EACH ROW EXECUTE FUNCTION ops.protect_succeeded_trend_run();

CREATE OR REPLACE FUNCTION ops.require_succeeded_trend_pointer() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM ops.trend_runs r
                   JOIN ops.current_publication p ON p.data_version=r.data_version
                   WHERE r.data_version=NEW.data_version
                     AND r.rules_version=NEW.rules_version
                     AND r.status='SUCCEEDED' AND p.id=1) THEN
        RAISE EXCEPTION 'Current trend pointer requires a successful run for current Gold';
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER require_succeeded_trend_pointer
BEFORE INSERT OR UPDATE ON ops.current_trend_run
FOR EACH ROW EXECUTE FUNCTION ops.require_succeeded_trend_pointer();
