"""Build and inspect incident-aware review priority scores for BookScope."""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import sys

from dotenv import load_dotenv
import psycopg

from modules.book_formats import FORMATS
from modules.bronze_loading import connect_database
from .store import CONFIG, ROOT, compare, explain, migrate, replay, run, status, top, validate


def _month(value: str) -> date:
    if len(value) != 7:
        raise ValueError("month must use YYYY-MM")
    result = date.fromisoformat(value + "-01")
    if result.strftime("%Y-%m") != value:
        raise ValueError("month must use YYYY-MM")
    return result


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="Install versioned decision score tables")
    commands.add_parser("status", help="Show latest and current decision runs")
    build = commands.add_parser("run", help="Score a published Gold/Trend/Incident version")
    build.add_argument("--publication", help="Gold data_version; defaults to current")
    build.add_argument("--config", type=Path, default=CONFIG)
    check = commands.add_parser("validate", help="Verify persisted scores and digest")
    check.add_argument("--publication", required=True)
    check.add_argument("--trend-rules-version", required=True)
    check.add_argument("--incident-policy-version", required=True)
    check.add_argument("--score-version", required=True)
    offline = commands.add_parser("replay", help="Recompute scores without writing facts")
    offline.add_argument("--publication", required=True)
    offline.add_argument("--config", type=Path, default=CONFIG)
    details = commands.add_parser("explain", help="Explain one book score")
    details.add_argument("--book-record-key", required=True)
    details.add_argument("--month", required=True)
    details.add_argument("--mode", choices=("RAW", "FLAGGED", "EXCLUDED"), default="FLAGGED")
    comparison = commands.add_parser("compare", help="Show all incident modes for one book")
    comparison.add_argument("--book-record-key", required=True)
    comparison.add_argument("--month", required=True)
    ranking = commands.add_parser("top", help="Show scored cohort candidates")
    ranking.add_argument("--month", required=True)
    ranking.add_argument("--format", dest="format_key", required=True,
                         choices=sorted(FORMATS))
    ranking.add_argument("--mode", choices=("RAW", "FLAGGED", "EXCLUDED"),
                         default="FLAGGED")
    ranking.add_argument("--k", type=int, default=20)
    args = parser.parse_args(argv)
    with connect_database() as conn:
        if args.command == "migrate":
            migrate(conn)
            report = {"status": "PASS"}
        elif args.command == "status":
            report = status(conn)
        elif args.command == "run":
            report = run(conn, version=args.publication, config_path=args.config)
        elif args.command == "validate":
            migrate(conn)
            report = validate(conn, args.publication, args.trend_rules_version,
                              args.incident_policy_version, args.score_version)
        elif args.command == "replay":
            report = replay(conn, version=args.publication, config_path=args.config)
        elif args.command == "explain":
            report = explain(conn, args.book_record_key, _month(args.month), args.mode)
        elif args.command == "compare":
            report = compare(conn, args.book_record_key, _month(args.month))
        else:
            report = top(conn, _month(args.month), args.format_key, args.mode, args.k)
    print(json.dumps(report, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, ArithmeticError, psycopg.Error) as exc:
        print(json.dumps({"error": {"type": type(exc).__name__, "message": str(exc)}},
                         ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
