"""Build, inspect and replay versioned evaluations of BookScope decisions."""

import argparse
import json
from pathlib import Path
import sys

from dotenv import load_dotenv
import psycopg

from modules.bronze_loading import connect_database
from modules.trend_analytics.store import CONFIG as TREND_CONFIG
from .store import CONFIG, ROOT, execute, migrate


def main() -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("migrate", help="Install the evaluation report table")
    for action, help_text in (
        ("run", "Build a report from a published Decision Support run"),
        ("show", "Print the full stored report as JSON"),
        ("status", "Show report status for the selected Decision Support version"),
        ("validate", "Check the stored report and Decision Support digests"),
        ("replay", "Recompute the report from published data and compare digests"),
    ):
        command = subcommands.add_parser(action, help=help_text)
        command.add_argument("--config", type=Path, default=CONFIG)
        command.add_argument("--decision", nargs=4, metavar=("GOLD", "TREND", "INCIDENT", "SCORE"),
                             help="Select a historical input by its four version identifiers")
        if action in ("run", "replay"):
            command.add_argument("--trend-config", type=Path, default=TREND_CONFIG)
    args = parser.parse_args()
    with connect_database() as conn:
        if args.command == "migrate":
            migrate(conn)
            report = {"status": "PASS"}
        else:
            report = execute(conn, action=args.command, config=args.config,
                             trend_config=getattr(args, "trend_config", TREND_CONFIG),
                             requested=tuple(args.decision) if args.decision else None)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, psycopg.Error) as exc:
        print(json.dumps({"error": {"type": type(exc).__name__, "message": str(exc)}},
                         ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
