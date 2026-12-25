"""Pure scoring rules; each evaluation uses only its six prior/current months."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN

from modules.book_formats import FORMATS


SIX = Decimal("0.000001")
CENT = Decimal("0.01")
MODES = ("RAW", "FLAGGED", "EXCLUDED")


@dataclass(frozen=True)
class ScorePolicy:
    score_version: str
    trend_rules_version: str
    incident_policy_version: str
    earliest_month: date
    volume_weight: Decimal
    growth_weight: Decimal
    stability_weight: Decimal
    minimum_comparable_books: int
    high_volume_threshold: Decimal
    positive_growth_threshold: Decimal
    stable_activity_threshold: Decimal
    top_k: int


def _month(value: str) -> date:
    if not isinstance(value, str) or len(value) != 7:
        raise ValueError("evaluation month must use YYYY-MM")
    result = date.fromisoformat(value + "-01")
    if result.strftime("%Y-%m") != value:
        raise ValueError("evaluation month must use YYYY-MM")
    return result


def load_policy(config: dict) -> ScorePolicy:
    if not isinstance(config, dict) or config.get("default_mode") != "FLAGGED":
        raise ValueError("decision policy requires FLAGGED as default mode")
    weights = config.get("weights")
    if not isinstance(weights, dict) or set(weights) != {"volume", "growth", "stability"}:
        raise ValueError("decision weights must define volume, growth, stability")
    version = config.get("score_version")
    trend_version = config.get("trend_rules_version")
    incident_version = config.get("incident_policy_version")
    if any(not isinstance(value, str) or not value.strip()
           for value in (version, trend_version, incident_version)):
        raise ValueError("score, trend, and incident policy versions are required")
    policy = ScorePolicy(
        score_version=version,
        trend_rules_version=trend_version,
        incident_policy_version=incident_version,
        earliest_month=_month(config.get("earliest_evaluation_month")),
        volume_weight=Decimal(weights["volume"]),
        growth_weight=Decimal(weights["growth"]),
        stability_weight=Decimal(weights["stability"]),
        minimum_comparable_books=config.get("minimum_comparable_books"),
        high_volume_threshold=Decimal(config["high_volume_threshold"]),
        positive_growth_threshold=Decimal(config["positive_growth_threshold"]),
        stable_activity_threshold=Decimal(config["stable_activity_threshold"]),
        top_k=config.get("top_k"),
    )
    all_values = (policy.volume_weight, policy.growth_weight,
                  policy.stability_weight, policy.high_volume_threshold,
                  policy.positive_growth_threshold, policy.stable_activity_threshold)
    if (any(not value.is_finite() or value < 0 or value > 1 for value in all_values)
            or policy.volume_weight + policy.growth_weight + policy.stability_weight != 1
            or type(policy.minimum_comparable_books) is not int
            or policy.minimum_comparable_books < 2
            or type(policy.top_k) is not int or not 1 <= policy.top_k <= 100):
        raise ValueError("invalid decision score thresholds or weights")
    return policy


def _next_month(month: date) -> date:
    return date(month.year + (month.month == 12), month.month % 12 + 1, 1)


def _bounded(value: Decimal) -> Decimal:
    return min(Decimal(1), max(Decimal(0), value)).quantize(SIX, rounding=ROUND_HALF_EVEN)


def _rank_scores(rows: list[dict]) -> None:
    ordered = sorted((r for r in rows if r["score"] is not None),
                     key=lambda r: (-r["score"], r["book_record_key"]))
    last_score = None
    rank = 0
    for position, row in enumerate(ordered, start=1):
        if row["score"] != last_score:
            rank = position
        row["rank"] = rank
        last_score = row["score"]


def score_books(months: list[date], books: dict[str, dict],
                policy: ScorePolicy) -> list[dict]:
    """Build RAW/FLAGGED/EXCLUDED rows for all cohort keys from the evaluation gate."""
    if (not months or any(_next_month(a) != b for a, b in zip(months, months[1:]))
            or policy.earliest_month not in months or not books):
        raise ValueError("decision input requires a complete calendar spine")
    for key, item in books.items():
        if (not key or item.get("format_key") not in FORMATS
                or len(item.get("rows", [])) != len(months)):
            raise ValueError("invalid book decision grain")
        for row in item["rows"]:
            raw, excluded = row["raw_checkouts"], row["excluded_checkouts"]
            if (raw is not None and (type(raw) is not int or raw < 0)
                    or excluded is not None and (type(excluded) is not int or excluded < 0)
                    or not isinstance(row["incident_ids"], list)
                    or type(row["excluded"]) is not bool):
                raise ValueError("invalid book observation or incident flag")
    output = []
    first_index = months.index(policy.earliest_month)
    for mode in MODES:
        for index in range(first_index, len(months)):
            month = months[index]
            for format_key in sorted(FORMATS):
                group = []
                for key in sorted(books):
                    item = books[key]
                    if item["format_key"] != format_key:
                        continue
                    window = item["rows"][index - 5:index + 1] if index >= 5 else []
                    values = [(r["excluded_checkouts"] if mode == "EXCLUDED"
                               else r["raw_checkouts"]) for r in window]
                    context_months = [m for m, r in zip(months[index - 5:index + 1], window)
                                      if r["incident_ids"]]
                    excluded_months = ([m for m, r in zip(months[index - 5:index + 1], window)
                                        if r["excluded"]] if mode == "EXCLUDED" else [])
                    observed = sum(value is not None for value in values)
                    complete = len(values) == 6 and observed == 6
                    previous = sum(values[:3]) if complete else None
                    recent = sum(values[3:]) if complete else None
                    growth = ((Decimal(recent - previous) / Decimal(previous))
                              .quantize(SIX, rounding=ROUND_HALF_EVEN)
                              if complete and previous > 0 else None)
                    status = ("INSUFFICIENT_RELIABLE_DATA" if
                              (mode == "FLAGGED" and context_months)
                              or (mode == "EXCLUDED" and excluded_months) else
                              "INSUFFICIENT_HISTORY" if not complete else
                              "UNDEFINED_GROWTH" if previous == 0 else
                              "CONTEXT" if mode == "RAW" and context_months else "READY")
                    limitations = ["SELECTED_COHORT_ONLY", "UNVALIDATED_WEIGHTS"]
                    if context_months:
                        limitations.append("INCIDENT_CONTEXT")
                    if status == "INSUFFICIENT_HISTORY":
                        limitations.append("MISSING_OBSERVATIONS")
                    elif status == "UNDEFINED_GROWTH":
                        limitations.append("ZERO_BASELINE")
                    elif status == "INSUFFICIENT_RELIABLE_DATA":
                        limitations.append("INCIDENT_WINDOW")
                    group.append({
                        "book_record_key": key, "evaluation_month": month,
                        "format_key": format_key, "incident_mode": mode,
                        "score": None, "rank": None, "component_scores": None,
                        "evidence_window": {
                            "start_month": months[index - 5].isoformat() if index >= 5 else None,
                            "end_month": month.isoformat(), "observed_months": observed,
                        },
                        "summary_metrics": {"previous_3m_checkouts": previous,
                                            "recent_3m_checkouts": recent,
                                            "growth_3m": float(growth) if growth is not None else None,
                                            "comparison_books": None},
                        "reliability_status": status,
                        "context_months": context_months,
                        "excluded_months": excluded_months,
                        "reason_codes": ([status] if status not in ("READY", "CONTEXT") else []),
                        "limitation_codes": sorted(limitations),
                        "_recent_values": values[3:] if complete else None,
                        "_growth": growth,
                    })
                eligible = [r for r in group if r["reliability_status"] in ("READY", "CONTEXT")]
                peer_count = len(eligible)
                if peer_count < policy.minimum_comparable_books:
                    for row in eligible:
                        row["reliability_status"] = "INSUFFICIENT_COMPARISON_SET"
                        row["reason_codes"] = ["INSUFFICIENT_COMPARISON_SET"]
                        row["limitation_codes"] = sorted(set(row["limitation_codes"])
                                                         | {"SMALL_COMPARISON_SET"})
                else:
                    volumes = [r["summary_metrics"]["recent_3m_checkouts"] for r in eligible]
                    for row in eligible:
                        volume = row["summary_metrics"]["recent_3m_checkouts"]
                        below = sum(other < volume for other in volumes)
                        tied = sum(other == volume for other in volumes) - 1
                        v = _bounded((Decimal(below) + Decimal(tied) / 2)
                                     / Decimal(peer_count - 1))
                        g = _bounded((row["_growth"] + 1) / 2)
                        recent_values = row["_recent_values"]
                        s = (_bounded(Decimal(min(recent_values)) /
                                      Decimal(max(recent_values)))
                             if max(recent_values) > 0 else Decimal(0))
                        row["component_scores"] = {"V": float(v), "G": float(g),
                                                   "S": float(s)}
                        row["score"] = (Decimal(100) *
                                        (policy.volume_weight * v +
                                         policy.growth_weight * g +
                                         policy.stability_weight * s)
                                        ).quantize(CENT, rounding=ROUND_HALF_EVEN)
                        reasons = []
                        if v >= policy.high_volume_threshold:
                            reasons.append("HIGH_VOLUME")
                        if g >= policy.positive_growth_threshold:
                            reasons.append("POSITIVE_GROWTH")
                        if s >= policy.stable_activity_threshold:
                            reasons.append("STABLE_ACTIVITY")
                        row["reason_codes"] = reasons or ["NO_STRONG_SIGNAL"]
                for row in group:
                    row["summary_metrics"]["comparison_books"] = peer_count
                    row.pop("_recent_values")
                    row.pop("_growth")
                _rank_scores(group)
                output.extend(group)
    return sorted(output, key=lambda r: (r["incident_mode"], r["book_record_key"],
                                         r["evaluation_month"]))
