"""Analyze incident context and policy sensitivity on published BookScope data."""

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
from .store import CONFIG, ROOT, compare, migrate, replay, run, status, validate


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="Install incident registry and scenario tables")
    commands.add_parser("status", help="Show latest run and current incident policy")
    build = commands.add_parser("run", help="Analyze a published Gold and Trend version")
    build.add_argument("--publication", help="Gold data_version; defaults to current")
    build.add_argument("--config", type=Path, default=CONFIG)
    check = commands.add_parser("validate", help="Verify persisted rows and digest")
    check.add_argument("--publication", required=True)
    check.add_argument("--trend-rules-version", required=True)
    check.add_argument("--policy-version", required=True)
    offline = commands.add_parser("replay", help="Recompute and compare without writing facts")
    offline.add_argument("--publication", required=True)
    offline.add_argument("--config", type=Path, default=CONFIG)
    sensitivity = commands.add_parser("compare", help="Inspect one monthly format scenario")
    sensitivity.add_argument("--month", required=True, help="YYYY-MM")
    sensitivity.add_argument("--format", dest="format_key", required=True,
                             choices=sorted(FORMATS))
    sensitivity.add_argument("--mode", default="FLAGGED",
                             choices=("RAW", "FLAGGED", "EXCLUDED"))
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
                              args.policy_version)
        elif args.command == "replay":
            report = replay(conn, version=args.publication, config_path=args.config)
        else:
            if len(args.month) != 7:
                raise ValueError("month must be YYYY-MM")
            report = compare(conn, date.fromisoformat(args.month + "-01"),
                             args.format_key, args.mode)
    print(json.dumps(report, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, ArithmeticError, psycopg.Error) as exc:
        print(json.dumps({"error": {"type": type(exc).__name__, "message": str(exc)}},
                         ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
