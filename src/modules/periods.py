"""Inclusive, immutable calendar and detail scope shared by every pipeline layer."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
import re
from zoneinfo import ZoneInfo

OVERVIEW = "ALL_ELIGIBLE_AGG"
SELECTED = "SELECTED_DETAIL"
FULL = "ALL_ELIGIBLE_DETAIL"
DETAIL_SCOPES = (SELECTED, FULL)
LATEST = "latest_complete_source_month"


def parse_period(period: str) -> tuple[int, int]:
    if not isinstance(period, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", period):
        raise ValueError(f"invalid period: {period!r}")
    return int(period[:4]), int(period[5:])


def iter_periods(start: str, end: str):
    first, last = parse_period(start), parse_period(end)
    if first > last:
        raise ValueError("period_start is after period_end")
    year, month = first
    while (year, month) <= last:
        yield f"{year:04d}-{month:02d}"
        year, month = year + (month == 12), month % 12 + 1


def scope_for(stream: str, detail_scope: str) -> str:
    if detail_scope not in DETAIL_SCOPES or stream not in ("monthly_overview", "book_details"):
        raise ValueError("invalid snapshot stream/scope")
    return OVERVIEW if stream == "monthly_overview" else detail_scope


@dataclass(frozen=True)
class PeriodScope:
    start: str
    end: str
    detail_scope: str = SELECTED

    def __post_init__(self):
        if parse_period(self.start) > parse_period(self.end):
            raise ValueError("period_start is after period_end")
        scope_for("book_details", self.detail_scope)

    @property
    def months(self) -> tuple[str, ...]:
        return tuple(iter_periods(self.start, self.end))

    @property
    def expected_count(self) -> int:
        return len(self.months) * 2

    def matches(self, rows: list[dict]) -> bool:
        expected = {(stream, scope_for(stream, self.detail_scope), month + "-01")
                    for month in self.months for stream in ("monthly_overview", "book_details")}
        return len(rows) == len(expected) and expected == {
            (r["stream"], r["scope_id"], str(r["month_start"])) for r in rows}

    @classmethod
    def from_selection(cls, rows: list[dict]) -> PeriodScope:
        months = [str(r["month_start"])[:7] for r in rows]
        scopes = {r["scope_id"] for r in rows if r["stream"] == "book_details"}
        if not months or len(scopes) != 1:
            raise ValueError("expected exactly one detail scope")
        period = cls(min(months), max(months), scopes.pop())
        if not period.matches(rows):
            raise ValueError("missing, duplicate or mismatched period scopes")
        return period

    def apply(self, config: dict) -> dict:
        return {**config, "period_start": self.start, "period_end": self.end,
                "detail_scope": self.detail_scope}

    def variables(self) -> dict:
        return {"resolved_period_start": self.start, "resolved_period_end": self.end,
                "detail_scope": self.detail_scope}


def add_period_args(parser):
    parser.add_argument("--start", help="First month (YYYY-MM), inclusive")
    parser.add_argument("--end", help="Last month (YYYY-MM) or latest")
    parser.add_argument("--detail-scope", choices=DETAIL_SCOPES)


def last_closed_month(today: date | None = None) -> str:
    today = today or datetime.now(ZoneInfo("America/Los_Angeles")).date()
    return (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def resolve_period(config: dict, start=None, end=None, detail_scope=None, *,
                   latest=None, today: date | None = None) -> PeriodScope:
    """Resolve a new run once. Explicit bounds never contact the source."""
    floor = config.get("history_start_month") or config["period_start"]
    scope = detail_scope or config.get("detail_scope", SELECTED)
    start = start or (floor if scope == FULL else config.get("period_start", floor))
    scope_for("book_details", scope)
    ceiling = last_closed_month(today)
    if parse_period(start) < parse_period(floor) or start > ceiling:
        raise ValueError("requested range outside configured range or closed months")
    end = end or config.get("period_end") or config.get("period_end_policy")
    if end in ("latest", LATEST):
        if latest is None:
            raise ValueError("specify --end YYYY-MM for an offline run")
        end = latest(ceiling)
    period = PeriodScope(start, end, scope)
    if period.end > ceiling:
        raise ValueError("requested range includes an unfinished month")
    return period


def offline_period(config: dict, args) -> PeriodScope:
    """Standalone checks include the latest local month even if one stream is missing."""
    scope = getattr(args, "detail_scope", None) or config.get("detail_scope", SELECTED)

    def local_end(ceiling):
        months = []
        for stream in ("monthly_overview", "book_details"):
            for path in (args.raw_root / stream).glob("year=*/month=*/snapshot=*/manifest.json"):
                manifest = json.loads(path.read_text(encoding="utf-8"))
                if manifest["scope_id"] == scope_for(stream, scope) and manifest["period"] <= ceiling:
                    months.append(manifest["period"])
        if not months:
            raise ValueError("no local snapshots, specify --end YYYY-MM")
        return max(months)

    return resolve_period(config, getattr(args, "start", None), getattr(args, "end", None),
                          scope, latest=local_end)
