CREATE SCHEMA IF NOT EXISTS ds;

CREATE TABLE IF NOT EXISTS ops.decision_runs (
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    incident_policy_version text NOT NULL,
    score_version text NOT NULL CHECK (length(trim(score_version)) > 0),
    status text NOT NULL CHECK (status IN ('RUNNING','SUCCEEDED','FAILED')),
    gold_output_sha256 char(64) NOT NULL CHECK (gold_output_sha256 ~ '^[0-9a-f]{64}$'),
    trend_result_sha256 char(64) NOT NULL CHECK (trend_result_sha256 ~ '^[0-9a-f]{64}$'),
    incident_result_sha256 char(64) NOT NULL CHECK (incident_result_sha256 ~ '^[0-9a-f]{64}$'),
    config_sha256 char(64) NOT NULL CHECK (config_sha256 ~ '^[0-9a-f]{64}$'),
    code_sha256 char(64) NOT NULL CHECK (code_sha256 ~ '^[0-9a-f]{64}$'),
    result_sha256 char(64) CHECK (result_sha256 ~ '^[0-9a-f]{64}$'),
    score_count integer CHECK (score_count >= 0),
    available_count integer CHECK (available_count >= 0),
    error_text text,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY (data_version,trend_rules_version,incident_policy_version,score_version),
    FOREIGN KEY (data_version,trend_rules_version,incident_policy_version)
        REFERENCES ops.incident_runs(data_version,trend_rules_version,policy_version),
    CHECK (status <> 'SUCCEEDED' OR
           (result_sha256 IS NOT NULL AND score_count IS NOT NULL
            AND available_count IS NOT NULL AND finished_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS ds.decision_scores (
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    incident_policy_version text NOT NULL,
    score_version text NOT NULL,
    incident_mode text NOT NULL CHECK (incident_mode IN ('RAW','FLAGGED','EXCLUDED')),
    scope_id text NOT NULL DEFAULT 'SELECTED_DETAIL'
        CHECK (scope_id='SELECTED_DETAIL'),
    book_record_key char(64) NOT NULL,
    evaluation_month date NOT NULL,
    format_key text NOT NULL,
    score numeric(8,2) CHECK (score BETWEEN 0 AND 100),
    rank integer CHECK (rank > 0),
    component_scores jsonb,
    evidence_window jsonb NOT NULL,
    summary_metrics jsonb NOT NULL,
    reliability_status text NOT NULL CHECK (reliability_status IN
        ('READY','CONTEXT','INSUFFICIENT_RELIABLE_DATA','INSUFFICIENT_HISTORY',
         'UNDEFINED_GROWTH','INSUFFICIENT_COMPARISON_SET')),
    context_months date[] NOT NULL,
    excluded_months date[] NOT NULL,
    reason_codes text[] NOT NULL,
    limitation_codes text[] NOT NULL,
    PRIMARY KEY (data_version,trend_rules_version,incident_policy_version,
                 score_version,incident_mode,book_record_key,evaluation_month),
    FOREIGN KEY (data_version,trend_rules_version,incident_policy_version,score_version)
        REFERENCES ops.decision_runs(data_version,trend_rules_version,
                                      incident_policy_version,score_version),
    FOREIGN KEY (data_version,trend_rules_version,incident_policy_version,
                 book_record_key,evaluation_month)
        REFERENCES ds.incident_books(data_version,trend_rules_version,policy_version,
                                     book_record_key,month_start),
    CHECK ((score IS NULL AND rank IS NULL AND component_scores IS NULL)
        OR (score IS NOT NULL AND rank IS NOT NULL AND component_scores IS NOT NULL)),
    CHECK (score IS NULL OR reliability_status IN ('READY','CONTEXT'))
);

CREATE TABLE IF NOT EXISTS ops.current_decision_run (
    id integer PRIMARY KEY DEFAULT 1 CHECK (id=1),
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    incident_policy_version text NOT NULL,
    score_version text NOT NULL,
    switched_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY (data_version,trend_rules_version,incident_policy_version,score_version)
        REFERENCES ops.decision_runs(data_version,trend_rules_version,
                                      incident_policy_version,score_version)
);

CREATE OR REPLACE VIEW ds.current_decision_scores AS
SELECT s.* FROM ds.decision_scores s
JOIN ops.current_decision_run r USING
    (data_version,trend_rules_version,incident_policy_version,score_version)
JOIN ops.current_publication p ON p.data_version=r.data_version AND p.id=1
JOIN ops.current_trend_run t ON t.data_version=r.data_version
    AND t.rules_version=r.trend_rules_version AND t.id=1
JOIN ops.current_incident_run i ON i.data_version=r.data_version
    AND i.trend_rules_version=r.trend_rules_version
    AND i.policy_version=r.incident_policy_version AND i.id=1
WHERE r.id=1;

CREATE OR REPLACE VIEW ds.current_flagged_decision_scores AS
SELECT * FROM ds.current_decision_scores WHERE incident_mode='FLAGGED';

CREATE INDEX IF NOT EXISTS ds_decision_scores_ranking_idx ON ds.decision_scores
    (data_version,trend_rules_version,incident_policy_version,score_version,
     incident_mode,evaluation_month,format_key,score DESC);

CREATE OR REPLACE FUNCTION ops.protect_decision_rows() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE run_status text;
BEGIN
    IF TG_OP='UPDATE' AND
       (OLD.data_version,OLD.trend_rules_version,OLD.incident_policy_version,
        OLD.score_version) IS DISTINCT FROM
       (NEW.data_version,NEW.trend_rules_version,NEW.incident_policy_version,
        NEW.score_version) THEN
        RAISE EXCEPTION 'Decision result identity cannot be changed';
    END IF;
    SELECT status INTO run_status FROM ops.decision_runs
    WHERE data_version=CASE WHEN TG_OP='INSERT' THEN NEW.data_version ELSE OLD.data_version END
      AND trend_rules_version=CASE WHEN TG_OP='INSERT' THEN NEW.trend_rules_version ELSE OLD.trend_rules_version END
      AND incident_policy_version=CASE WHEN TG_OP='INSERT' THEN NEW.incident_policy_version ELSE OLD.incident_policy_version END
      AND score_version=CASE WHEN TG_OP='INSERT' THEN NEW.score_version ELSE OLD.score_version END
    FOR SHARE;
    IF run_status='SUCCEEDED' THEN
        RAISE EXCEPTION 'Succeeded decision scores are immutable';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER protect_decision_rows BEFORE INSERT OR UPDATE OR DELETE
ON ds.decision_scores FOR EACH ROW EXECUTE FUNCTION ops.protect_decision_rows();

CREATE OR REPLACE FUNCTION ops.protect_decision_truncate() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Decision score storage cannot be truncated';
END;
$$;
CREATE OR REPLACE TRIGGER protect_decision_truncate BEFORE TRUNCATE
ON ds.decision_scores FOR EACH STATEMENT EXECUTE FUNCTION ops.protect_decision_truncate();

CREATE OR REPLACE FUNCTION ops.protect_decision_run() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.status='SUCCEEDED' THEN
        RAISE EXCEPTION 'Succeeded decision run metadata is immutable';
    END IF;
    IF TG_OP='DELETE' THEN RETURN OLD; END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER protect_decision_run BEFORE UPDATE OR DELETE
ON ops.decision_runs FOR EACH ROW EXECUTE FUNCTION ops.protect_decision_run();

CREATE OR REPLACE FUNCTION ops.require_current_decision_run() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM ops.decision_runs r
        JOIN ops.current_publication p ON p.data_version=r.data_version AND p.id=1
        JOIN ops.current_trend_run t ON t.data_version=r.data_version
          AND t.rules_version=r.trend_rules_version AND t.id=1
        JOIN ops.current_incident_run i ON i.data_version=r.data_version
          AND i.trend_rules_version=r.trend_rules_version
          AND i.policy_version=r.incident_policy_version AND i.id=1
        WHERE r.data_version=NEW.data_version
          AND r.trend_rules_version=NEW.trend_rules_version
          AND r.incident_policy_version=NEW.incident_policy_version
          AND r.score_version=NEW.score_version AND r.status='SUCCEEDED'
    ) THEN
        RAISE EXCEPTION 'Current decision pointer requires successful current inputs';
    END IF;
    RETURN NEW;
END;
$$;
CREATE OR REPLACE TRIGGER require_current_decision_run BEFORE INSERT OR UPDATE
ON ops.current_decision_run FOR EACH ROW EXECUTE FUNCTION ops.require_current_decision_run();
