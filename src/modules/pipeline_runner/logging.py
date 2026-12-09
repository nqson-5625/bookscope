"""Consistent structured JSON output helpers."""

import json
import sys


def emit(record: dict, *, error: bool = False) -> None:
    print(json.dumps(record, ensure_ascii=False, separators=(",", ":"), default=str),
          file=sys.stderr if error else sys.stdout, flush=True)
