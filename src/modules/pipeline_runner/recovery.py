"""Validation and reporting for offline snapshot/publication recovery."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from modules.periods import PeriodScope
from modules.raw_snapshot import verify_snapshot


def validate_publication(conn, version: str) -> dict:
    row = conn.execute("""SELECT data_version,status,output_sha256,dq_run_id::text
        FROM ops.data_publications WHERE data_version=%s""", (version,)).fetchone()
    if row is None or row[1] != "PUBLISHED":
        raise ValueError(f"publication is not PUBLISHED: {version}")
    pointer = conn.execute("SELECT data_version FROM ops.current_publication WHERE id=1").fetchone()
    snapshots = conn.execute("""SELECT p.snapshot_id,s.manifest_path,p.manifest_sha256,
        p.stream,p.scope_id,p.month_start,s.stream,s.scope_id,s.period
        FROM ops.publication_snapshots p
        JOIN ops.data_snapshots s USING(snapshot_id)
        WHERE p.data_version=%s ORDER BY p.snapshot_id""",
        (version,)).fetchall()
    period = PeriodScope.from_selection([
        {"stream": r[3], "scope_id": r[4], "month_start": r[5]} for r in snapshots])
    dq = conn.execute("""SELECT stream,details->>'scope_id',month_start,snapshot_id
        FROM ops.dq_results WHERE run_id=%s AND metric_code='SNAPSHOT_SELECTION'
        ORDER BY snapshot_id""", (row[3],)).fetchall()
    if dq != [(r[3], r[4], r[5], r[0]) for r in snapshots]:
        raise ValueError("publication snapshots do not match the original DQ selection")
    verified = []
    for (snapshot_id, manifest_path, expected_sha, stream, scope_id, month,
         registered_stream, registered_scope, registered_month) in snapshots:
        if (stream, scope_id, month) != (registered_stream, registered_scope, registered_month):
            raise ValueError(f"publication/registry snapshot scope mismatch: {snapshot_id}")
        path = Path(manifest_path)
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != expected_sha.strip():
            raise ValueError(f"publication manifest missing or changed: {snapshot_id}")
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if (manifest.get("snapshot_id") != snapshot_id or manifest.get("status") != "COMPLETE"
                or manifest.get("stream") != stream or manifest.get("scope_id") != scope_id
                or manifest.get("period") != month.strftime("%Y-%m")):
            raise ValueError(f"publication snapshot identity/status mismatch: {snapshot_id}")
        verify_snapshot(path.parent)
        verified.append(snapshot_id)
    from modules.gold_analytics_marts.digest import output_sha256
    digest, counts = output_sha256(conn, "gold", version)
    if digest != row[2].strip():
        raise ValueError("published Gold output digest mismatch")
    return {**period.variables(), "data_version": row[0].strip(), "status": row[1],
            "current": bool(pointer and pointer[0].strip() == version),
            "dq_run_id": row[3], "output_sha256": digest,
            "snapshot_count": len(verified), "snapshots": verified,
            "counts": counts}


def pinned_snapshot(conn, snapshot_id: str) -> dict | None:
    row = conn.execute("""SELECT p.data_version,p.snapshot_id,p.manifest_sha256,
        s.manifest_path FROM ops.publication_snapshots p
        JOIN ops.data_snapshots s USING(snapshot_id)
        WHERE p.snapshot_id=%s AND p.data_version=(
          SELECT data_version FROM ops.current_publication WHERE id=1)""",
        (snapshot_id,)).fetchone()
    return ({"data_version": row[0].strip(), "snapshot_id": row[1],
             "manifest_sha256": row[2].strip(), "manifest_path": row[3]}
            if row else None)
