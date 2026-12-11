# Pipeline Runner

`modules.pipeline_runner` is the CLI coordinator for the existing ingestion,
Raw, Bronze, Silver, DQ, and Gold modules. It does not implement their ETL or
publication logic. Run from the repository root with `PYTHONPATH=src` (or an
installed environment that exposes `src`). PostgreSQL must be available and
`.env` must contain the same `BOOKSCOPE_DB_*` settings used by Bronze.

## Commands

```powershell
$env:PYTHONPATH = "src"
python -m modules.pipeline_runner refresh --start 2023-01 --end 2025-12 --stream both
python -m modules.pipeline_runner status
python -m modules.pipeline_runner validate --publication <data-version>
python -m modules.pipeline_runner replay
python -m modules.pipeline_runner replay --snapshot-id <snapshot-id>
```

The requested refresh period must be within `configs/project_foundation.json`.
The project currently has a canonical 36-month Silver/DQ/Gold scope. Those
modules keep enforcing their full-scope gates even when extraction is requested
for a smaller period; partial refreshes therefore succeed only when the
remaining required Raw/Bronze evidence is already present.

Debug and recovery can start at or run one step:

```powershell
python -m modules.pipeline_runner refresh --start 2023-01 --end 2025-12 --from-step bronze --run-id <failed-run-uuid>
python -m modules.pipeline_runner refresh --start 2023-01 --end 2025-12 --only-step silver --run-id <run-uuid>
```

Dependencies must already be `SUCCEEDED` in that run. `--run-id` resumes only a
`FAILED` or incomplete run; completed steps are reused. Ingestion retries the
whole CLI invocation at most twice after its first attempt and passes
`--resume`, so verified snapshots are reused. Failed/incomplete snapshots are
not selected as Raw complete evidence. Replay is offline: an optional snapshot
ID must be pinned to the current publication, and Gold's replay implementation
rechecks all pinned manifests, DQ provenance, code, output digest, and data
version.

## Lifecycle and dependencies

```text
ingestion -> raw_snapshot -> bronze -> silver -> data_quality -> gold -> publish
```

Each step has a row in `ops.pipeline_run_steps` with status `CREATED`,
`RUNNING`, `SUCCEEDED`, `FAILED`, or `SKIPPED`, start/end timestamps,
`elapsed_seconds`, and JSON result/error. Run-level records live in
`ops.pipeline_runs`; a failed run can be resumed with its UUID. Month-scoped
session advisory locks serialize overlapping refresh ranges, and Bronze and
Gold retain their own per-snapshot and Gold-build advisory locks. Gold publication remains atomic and
append-only by `data_version`; runner failure never moves
`ops.current_publication`.

Before Silver, the existing Silver module audits configured Raw snapshots and
verifies registered manifests and Bronze reconciliation. Before Gold,
Data Quality must pass; Gold's existing pin/build gates verify the complete
snapshot selection and manifest checksums, dbt evidence, output digest, and
publication invariants. The publish step validates the resulting current
publication and pinned Raw manifests. The runner exposes no success exit code
when a required step fails.

Silver invokes `dbt build --exclude tag:gold`: this keeps all Silver models,
source tests and standalone Silver tests in the same invocation. Gold runs
later with its pinned build ID and isolated staging schema. DQ accepts this
Gold-only exclusion and still requires every Silver model and test exactly
once, with matching invocation IDs and successful results. Other exclusions
and partial selections remain blocked.

`--only-step` is intended for a step in an existing run whose dependencies
already succeeded. For a failed run, use `--run-id` and either omit step
selection to continue unfinished steps or use `--from-step` at the failed
stage. A full `refresh` runs all remaining stages in order.

## Status output

All CLI reports are JSON. `status` includes the most recent pipeline run and
step timings, the current DQ gate, and the publication pointer. For example:

```json
{"run":{"run_id":"7af4...","operation":"REFRESH","status":"PUBLISHED",
 "steps":[{"name":"bronze","status":"SUCCEEDED","elapsed_seconds":12.4}]},
 "dq_gate":{"status":"PASS","expected":72,"matched":72,"blocks":0},
 "current_publication":{"data_version":"a14c...","status":"PUBLISHED"}}
```

## Recovery boundaries

- A `FAILED` step preserves its structured error and elapsed time. Inspect it
  with `status`, correct the cause, then resume with `--run-id`.
- A Gold failure leaves its build in the existing Gold `FAILED` state and keeps
  the previous publication pointer. Gold advisory locking continues to protect
  dbt RAM use.
- `replay` currently reproduces the current complete Gold publication pin; it
  is not a partial-month rebuild. `--snapshot-id` checks membership in that pin.
- Replay requires the original Raw manifests/parts, cohort/config/code, and
  database DQ and Bronze evidence to remain available and unchanged. It cannot
  reconstruct deleted files or a historical environment that is no longer
  present.
