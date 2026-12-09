"""Analyze published BookScope Gold trends and robust anomalies."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from dotenv import load_dotenv
import psycopg

from modules.bronze_loading import connect_database
from .store import CONFIG, ROOT, migrate, replay, run, status, validate


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="Install versioned trend tables")
    commands.add_parser("status", help="Show latest run and active trend version")
    build = commands.add_parser("run", help="Analyze a published Gold version")
    build.add_argument("--publication", help="Gold data_version; defaults to current")
    build.add_argument("--config", type=Path, default=CONFIG)
    check = commands.add_parser("validate", help="Verify stored row counts and digest")
    check.add_argument("--publication", required=True)
    check.add_argument("--rules-version", required=True)
    offline = commands.add_parser("replay", help="Recompute and compare without writing")
    offline.add_argument("--publication", required=True)
    offline.add_argument("--config", type=Path, default=CONFIG)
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
            report = validate(conn, args.publication, args.rules_version)
        else:
            report = replay(conn, version=args.publication, config_path=args.config)
    print(json.dumps(report, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, ArithmeticError, psycopg.Error) as exc:
        print(json.dumps({"error": {"type": type(exc).__name__, "message": str(exc)}},
                         ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
