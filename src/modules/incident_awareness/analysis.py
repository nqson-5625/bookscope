"""Calendar-aware incident flags and hypothetical exclusion calculations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from urllib.parse import urlparse

from modules.book_formats import FORMATS
from modules.trend_analytics.analysis import SeriesPolicy, analyze_series


SCALE = Decimal("0.000001")


@dataclass(frozen=True)
class Incident:
    incident_id: str
    event_date: date
    start_month: date
    end_month: date
    context_formats: frozenset[str]
    excluded_formats: frozenset[str]
    evidence_note: str
    source_urls: tuple[str, ...]

    def covers(self, month: date, format_key: str) -> bool:
        return self.start_month <= month <= self.end_month and format_key in self.context_formats

    def excludes(self, month: date, format_key: str) -> bool:
        return self.start_month <= month <= self.end_month and format_key in self.excluded_formats


def _month(value: str) -> date:
    if not isinstance(value, str) or len(value) != 7:
        raise ValueError("incident month must use YYYY-MM")
    parsed = date.fromisoformat(value + "-01")
    if parsed.strftime("%Y-%m") != value:
        raise ValueError("incident month must use YYYY-MM")
    return parsed


def load_policy(config: dict) -> tuple[str, str, int, tuple[Incident, ...]]:
    if not isinstance(config, dict):
        raise ValueError("incident policy must be an object")
    version, trend = config.get("policy_version"), config.get("trend_rules_version")
    top_n = config.get("rank_top_n")
    if (not isinstance(version, str) or not version.strip()
            or not isinstance(trend, str) or not trend.strip()
            or config.get("default_mode") != "FLAGGED"
            or type(top_n) is not int or top_n < 1 or top_n > 100):
        raise ValueError("invalid incident policy identity or rank_top_n")
    raw_incidents = config.get("incidents")
    if not isinstance(raw_incidents, list) or not raw_incidents:
        raise ValueError("incident registry must be nonempty")
    incidents = []
    for item in raw_incidents:
        if not isinstance(item, dict):
            raise ValueError("incident entry must be an object")
        incident_id = item.get("incident_id")
        event_date = date.fromisoformat(item["event_date"])
        start, end = _month(item["start_month"]), _month(item["end_month"])
        contexts = item.get("context_formats")
        excluded = item.get("excluded_formats")
        urls = item.get("source_urls")
        note = item.get("evidence_note")
        if (not isinstance(incident_id, str) or not incident_id.strip()
                or not isinstance(contexts, list) or not contexts
                or len(contexts) != len(set(contexts)) or not set(contexts) <= FORMATS
                or not isinstance(excluded, list)
                or len(excluded) != len(set(excluded))
                or not set(excluded) <= set(contexts)
                or start > end or not start <= event_date < _next_month(end)
                or not isinstance(note, str) or not note.strip()
                or not isinstance(urls, list) or not urls
                or any(not isinstance(url, str) or urlparse(url).scheme != "https"
                       or not urlparse(url).netloc for url in urls)):
            raise ValueError(f"invalid incident entry: {incident_id}")
        incidents.append(Incident(incident_id, event_date, start, end,
                                  frozenset(contexts), frozenset(excluded),
                                  note, tuple(urls)))
    if len({item.incident_id for item in incidents}) != len(incidents):
        raise ValueError("duplicate incident_id")
    return version, trend, top_n, tuple(sorted(incidents, key=lambda x: x.incident_id))


def _next_month(month: date) -> date:
    return date(month.year + (month.month == 12), month.month % 12 + 1, 1)


def rate(current: int | None, previous: int | None) -> tuple[Decimal | None, str]:
    if current is None or previous is None:
        return None, "MISSING_MONTH"
    if previous == 0:
        return None, "NEW_ACTIVITY" if current else "NO_ACTIVITY"
    return ((Decimal(current - previous) / Decimal(previous))
            .quantize(SCALE, rounding=ROUND_HALF_EVEN), "OK")


def analyze_scenario(months: list[date], values: list[int | None],
                     format_key: str, incidents: tuple[Incident, ...],
                     trend_policy: SeriesPolicy) -> list[dict]:
    if (len(months) != len(values) or not months or format_key not in FORMATS
            or any(_next_month(a) != b for a, b in zip(months, months[1:]))):
        raise ValueError("scenario requires a contiguous calendar series")
    if any(v is not None and (type(v) is not int or v < 0) for v in values):
        raise ValueError("checkouts must be nonnegative integers or missing")
    excluded = [None if any(i.excludes(m, format_key) for i in incidents) else v
                for m, v in zip(months, values)]
    trends = analyze_series(excluded, trend_policy)
    result = []
    for index, (month, raw, value, trend) in enumerate(zip(months, values, excluded, trends)):
        context_ids = [i.incident_id for i in incidents if i.covers(month, format_key)]
        excluded_ids = [i.incident_id for i in incidents if i.excludes(month, format_key)]
        previous = excluded[index - 1] if index >= 1 else None
        year_ago = excluded[index - 12] if index >= 12 else None
        mom, mom_status = rate(value, previous)
        yoy, yoy_status = rate(value, year_ago)
        if index == 0 and value is not None:
            mom_status = "INSUFFICIENT_HISTORY"
        if index < 12 and value is not None:
            yoy_status = "INSUFFICIENT_HISTORY"
        window = excluded[index - 2:index + 1] if index >= 2 else []
        rolling = sum(window) if len(window) == 3 and all(v is not None for v in window) else None
        result.append({"month_start": month, "raw_checkouts": raw,
                       "context_ids": context_ids, "excluded_ids": excluded_ids,
                       "excluded_checkouts": value, "excluded_mom": mom,
                       "excluded_mom_status": mom_status, "excluded_yoy": yoy,
                       "excluded_yoy_status": yoy_status,
                       "excluded_rolling_3m_sum": rolling,
                       "excluded_growth_3m": trend["growth_3m"],
                       "excluded_growth_status": trend["growth_status"],
                       "excluded_trend_label": trend["trend_label"],
                       "excluded_anomaly_status": trend["anomaly_status"]})
    return result


def competition_ranks(values: dict[str, int | None]) -> dict[str, int | None]:
    """Rank observed three-month volumes; ties share their competition rank."""
    ordered = sorted(((key, value) for key, value in values.items() if value is not None),
                     key=lambda item: (-item[1], item[0]))
    ranks: dict[str, int | None] = {key: None for key in values}
    previous = None
    rank = 0
    for position, (key, value) in enumerate(ordered, start=1):
        if value != previous:
            rank = position
        ranks[key] = rank
        previous = value
    return ranks
