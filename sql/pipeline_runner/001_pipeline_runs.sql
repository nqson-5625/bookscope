BEGIN;
CREATE SCHEMA IF NOT EXISTS ops;

CREATE TABLE IF NOT EXISTS ops.pipeline_runs (
    run_id text PRIMARY KEY CHECK (length(trim(run_id)) > 0),
    operation text NOT NULL CHECK (length(trim(operation)) > 0),
    status text NOT NULL CHECK (status IN (
        'CREATED','EXTRACTING','RAW_READY','BRONZE_READY','SILVER_VALIDATED',
        'GOLD_VALIDATED','DS_VALIDATED','PUBLISHED','FAILED','QUARANTINED')),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    config_sha256 text CHECK (config_sha256 ~ '^[0-9a-f]{64}$'),
    details jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(details)='object'),
    CHECK (finished_at IS NULL OR finished_at >= started_at)
);

CREATE TABLE IF NOT EXISTS ops.pipeline_run_steps (
    run_id text NOT NULL REFERENCES ops.pipeline_runs(run_id),
    step_name text NOT NULL CHECK (step_name IN
      ('ingestion','raw_snapshot','bronze','silver','data_quality','gold','publish')),
    status text NOT NULL CHECK (status IN ('CREATED','RUNNING','SUCCEEDED','FAILED','SKIPPED')),
    started_at timestamptz,
    finished_at timestamptz,
    elapsed_seconds double precision CHECK (elapsed_seconds IS NULL OR elapsed_seconds >= 0),
    error_json jsonb CHECK (error_json IS NULL OR jsonb_typeof(error_json)='object'),
    result_json jsonb CHECK (result_json IS NULL OR jsonb_typeof(result_json)='object'),
    PRIMARY KEY (run_id,step_name),
    CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);
CREATE INDEX IF NOT EXISTS pipeline_runs_recent_idx ON ops.pipeline_runs(started_at DESC);
COMMIT;
