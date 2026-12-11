CREATE TABLE IF NOT EXISTS ds.evaluation_reports (
    data_version char(64) NOT NULL,
    trend_rules_version text NOT NULL,
    incident_policy_version text NOT NULL,
    score_version text NOT NULL,
    evaluation_version text NOT NULL CHECK (length(trim(evaluation_version)) > 0),
    decision_result_sha256 char(64) NOT NULL CHECK (decision_result_sha256 ~ '^[0-9a-f]{64}$'),
    code_sha256 char(64) NOT NULL CHECK (code_sha256 ~ '^[0-9a-f]{64}$'),
    config_sha256 char(64) NOT NULL CHECK (config_sha256 ~ '^[0-9a-f]{64}$'),
    report_sha256 char(64) NOT NULL CHECK (report_sha256 ~ '^[0-9a-f]{64}$'),
    report jsonb NOT NULL CHECK (jsonb_typeof(report) = 'object'),
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (data_version,trend_rules_version,incident_policy_version,score_version,evaluation_version),
    FOREIGN KEY (data_version,trend_rules_version,incident_policy_version,score_version)
        REFERENCES ops.decision_runs (data_version,trend_rules_version,incident_policy_version,score_version)
);

CREATE OR REPLACE FUNCTION ds.require_evaluation_input() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM ops.decision_runs r
        WHERE (r.data_version,r.trend_rules_version,r.incident_policy_version,r.score_version) =
              (NEW.data_version,NEW.trend_rules_version,NEW.incident_policy_version,NEW.score_version)
              AND r.status='SUCCEEDED' AND r.result_sha256=NEW.decision_result_sha256
    ) THEN
        RAISE EXCEPTION 'Evaluation requires a matching successful decision run';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE TRIGGER require_evaluation_input
BEFORE INSERT ON ds.evaluation_reports
FOR EACH ROW EXECUTE FUNCTION ds.require_evaluation_input();

CREATE OR REPLACE FUNCTION ds.protect_evaluation_reports() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Published evaluation reports are immutable';
END;
$$;

CREATE OR REPLACE TRIGGER protect_evaluation_reports
BEFORE UPDATE OR DELETE OR TRUNCATE ON ds.evaluation_reports
FOR EACH STATEMENT EXECUTE FUNCTION ds.protect_evaluation_reports();
