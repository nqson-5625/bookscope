"""Evaluate historical selections against separately observed outcomes."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN

from modules.book_formats import FORMATS
from modules.decision_support.analysis import CENT, MODES
from modules.incident_awareness.analysis import competition_ranks
from modules.trend_analytics.analysis import SeriesPolicy, analyze_series


METHODS = ("COMPOSITE", "VOLUME", "GROWTH")
HORIZON = 3


@dataclass(frozen=True)
class EvaluationPolicy:
    version: str
    top_k: int
    continuation_ratio: Decimal
    weights: dict[str, tuple[Decimal, Decimal, Decimal]]
    trend_thresholds: dict[str, Decimal]


def load_policy(config: dict) -> EvaluationPolicy:
    version, k = config["evaluation_version"], config["top_k"]
    ratio = Decimal(config["continuation_ratio"])
    if (not isinstance(version, str) or not version.strip() or type(k) is not int
            or not 1 <= k <= 100 or not ratio.is_finite() or ratio <= 0):
        raise ValueError("invalid evaluation version, top_k or continuation ratio")
    scenarios = config["weight_scenarios"]
    if not isinstance(scenarios, dict) or not scenarios:
        raise ValueError("weight scenarios are required")
    weights = {}
    for name, fields in sorted(scenarios.items()):
        if (not name or name in METHODS or not isinstance(fields, dict)
                or set(fields) != {"volume", "growth", "stability"}):
            raise ValueError(f"invalid weight scenario: {name}")
        values = tuple(Decimal(fields[key]) for key in ("volume", "growth", "stability"))
        if (any(not x.is_finite() or x < 0 or x > 1 for x in values)
                or sum(values) != 1):
            raise ValueError(f"invalid weights: {name}")
        weights[name] = values
    thresholds = {name: Decimal(value) for name, value in config["trend_thresholds"].items()}
    if (not thresholds or "PUBLISHED_THRESHOLD" in thresholds
            or any(not name or not value.is_finite() or value <= 0
                   for name, value in thresholds.items())):
        raise ValueError("invalid trend threshold scenarios")
    return EvaluationPolicy(version, k, ratio, weights, thresholds)


def rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 6) if denominator else None


def select(values: dict, k: int) -> list[str]:
    """Exact K when available, with a deterministic key tie-break."""
    return sorted(values, key=lambda key: (-values[key], key))[:k]


def outcome(future: list[dict], mode: str, recent: int,
            ratio: Decimal) -> tuple[str, bool | None, bool]:
    if len(future) < HORIZON:
        return "NO_FUTURE_WINDOW", None, False
    context = any(row["incident_ids"] for row in future)
    if (mode == "FLAGGED" and context
            or mode == "EXCLUDED" and any(row["excluded"] for row in future)):
        return "FUTURE_INCIDENT", None, context
    field = "excluded_checkouts" if mode == "EXCLUDED" else "raw_checkouts"
    values = [row[field] for row in future]
    if any(value is None for value in values):
        return "FUTURE_MISSING", None, context
    total = sum(values)
    return "LABELED", total > 0 and total >= recent * ratio, context


def _measurement(selected: list[str], labels: dict, k: int) -> dict:
    statuses = Counter()
    hits = context = 0
    for key in selected:
        status, hit, flagged = labels[key]
        statuses[status] += 1
        hits += bool(hit)
        context += flagged
    observed = statuses["LABELED"]
    size = len(selected)
    return {
        "selected": size, "labeled": observed, "hits": hits,
        "top_book_record_keys": selected,
        "precision_at_k": rate(hits, k) if observed == k else None,
        "precision_observed": rate(hits, observed),
        "unlabeled_rate": rate(size - observed, size),
        "precision_at_k_bounds": [rate(hits, k), rate(hits + k - observed, k)]
        if size == k else None,
        "future_context_count": context,
        "unlabeled_reasons": {key: count for key, count in statuses.items() if key != "LABELED"},
    }


def _sensitivity(base: dict, variant: dict, k: int) -> dict:
    base_top, variant_top = set(select(base, k)), set(select(variant, k))
    shared = base.keys() & variant.keys()
    base_ranks, other_ranks = competition_ranks(base), competition_ranks(variant)
    changed = sum(base_ranks[key] != other_ranks[key] for key in shared)
    return {
        "base_top_count": len(base_top), "variant_top_count": len(variant_top),
        "top_overlap": len(base_top & variant_top), "top_union": len(base_top | variant_top),
        "jaccard_top_k": rate(len(base_top & variant_top), len(base_top | variant_top)),
        "base_ranked": len(base), "variant_ranked": len(variant), "shared_ranked": len(shared),
        "rank_changed": changed, "rank_change_rate": rate(changed, len(shared)),
    }


def _values(rows: list[dict], policy: EvaluationPolicy) -> dict[str, dict]:
    result = {name: {} for name in (*METHODS, *policy.weights)}
    for row in rows:
        if row["score"] is None:
            continue
        key, summary = row["book_record_key"], row["summary_metrics"]
        components = [Decimal(str(row["component_scores"][field])) for field in ("V", "G", "S")]
        result["COMPOSITE"][key] = row["score"]
        result["VOLUME"][key] = summary["recent_3m_checkouts"]
        result["GROWTH"][key] = Decimal(str(summary["growth_3m"]))
        for name, weights in policy.weights.items():
            total = 100 * sum(component * weight for component, weight in zip(components, weights))
            result[name][key] = total.quantize(CENT, rounding=ROUND_HALF_EVEN)
    return result


def _aggregate(folds: list[dict], k: int) -> dict:
    measurements = [fold["methods"] for fold in folds]
    by_method = {}
    for method in METHODS:
        rows = [methods[method] for methods in measurements]
        complete = [row for row in rows if row["precision_at_k"] is not None]
        selected, observed, hits = (sum(row[field] for row in rows)
                                    for field in ("selected", "labeled", "hits"))
        reasons = Counter()
        for row in rows:
            reasons.update(row["unlabeled_reasons"])
        by_method[method] = {
            "strict_folds": len(complete),
            "mean_precision_at_k": rate(sum(row["hits"] for row in complete), k * len(complete)),
            "selected": selected, "labeled": observed, "hits": hits,
            "precision_observed": rate(hits, observed),
            "unlabeled_rate": rate(selected - observed, selected),
            "unlabeled_reasons": dict(reasons),
        }
    paired = {}
    for method in METHODS[1:]:
        differences = [fold["comparisons"][method]["hit_delta"] for fold in folds
                       if fold["comparisons"][method]["hit_delta"] is not None]
        paired[method] = {
            "comparable_folds": len(differences),
            "mean_precision_delta": rate(sum(differences), len(differences) * k),
            "wins": sum(value > 0 for value in differences),
            "ties": differences.count(0), "losses": sum(value < 0 for value in differences),
        }
    return {"folds": len(folds), "fold_status_counts": dict(Counter(f["status"] for f in folds)),
            "methods": by_method, "paired": paired}


def evaluate(months: list[date], scores: list[dict], books: dict,
             earliest: date, policy: EvaluationPolicy) -> dict:
    """Form selections from score rows before looking up any future outcomes."""
    positions = {month: index for index, month in enumerate(months)}
    if not months or any((b.year - a.year) * 12 + b.month - a.month != 1
                         for a, b in zip(months, months[1:])):
        raise ValueError("evaluation requires consecutive calendar months")
    groups = defaultdict(list)
    for row in scores:
        month, fmt, mode = row["evaluation_month"], row["format_key"], row["incident_mode"]
        if (month < earliest or month not in positions or fmt not in FORMATS or mode not in MODES
                or row["scope_id"] != "SELECTED_DETAIL"
                or row["book_record_key"] not in books):
            raise ValueError("score row violates the evaluation calendar or cohort")
        groups[month, fmt, mode].append(row)
    if not groups:
        raise ValueError("no published decision scores to evaluate")
    first_month = min(month for month, _, _ in groups)
    cohort_sizes = Counter(book["format_key"] for book in books.values())
    folds, weights, incident = [], [], []
    for month in months[positions[first_month]:]:
        for fmt, cohort_size in sorted(cohort_sizes.items()):
            mode_scores, mode_alerts = {}, {}
            for mode in MODES:
                rows = groups[month, fmt, mode]
                if (len(rows) != cohort_size or len({r["book_record_key"] for r in rows}) != cohort_size
                        or any(books[r["book_record_key"]]["format_key"] != fmt for r in rows)):
                    raise ValueError("incomplete decision score cohort for evaluation")
                values = _values(rows, policy)
                future_slice = slice(positions[month] + 1, positions[month] + 1 + HORIZON)
                full_horizon = future_slice.stop <= len(months)
                selected = {method: select(values[method], policy.top_k) for method in METHODS}
                labels = {
                    key: outcome(books[key]["rows"][future_slice], mode, values["VOLUME"][key],
                                 policy.continuation_ratio)
                    for key in set().union(*selected.values())
                }
                measurements = {method: _measurement(keys, labels, policy.top_k)
                                for method, keys in selected.items()}
                comparisons = {}
                composite = measurements["COMPOSITE"]
                for method in METHODS[1:]:
                    baseline = measurements[method]
                    complete = (composite["precision_at_k"] is not None
                                and baseline["precision_at_k"] is not None)
                    delta = composite["hits"] - baseline["hits"] if complete else None
                    comparisons[method] = {"hit_delta": delta,
                                           "precision_delta": rate(delta, policy.top_k)
                                           if complete else None}
                    if delta:
                        for source, other in (("COMPOSITE", method), (method, "COMPOSITE")):
                            only = [key for key in selected[source] if key not in selected[other]]
                            comparisons[method][f"{source.lower()}_only_examples"] = [
                                {"book_record_key": key, "continuation": labels[key][1]}
                                for key in only[:3]
                            ]
                common = {"evaluation_month": month.isoformat(), "format_key": fmt, "mode": mode}
                mode_scores[mode] = values["COMPOSITE"]
                mode_alerts[mode] = Counter(row["reliability_status"] for row in rows)
                available = len(values["COMPOSITE"])
                folds.append({**common, "historical_candidates": available,
                              "status": ("NO_FUTURE_WINDOW" if not full_horizon else
                                         "INSUFFICIENT_CANDIDATES" if available < policy.top_k else
                                         "EVALUATED"),
                              "methods": measurements, "comparisons": comparisons})
                for name in policy.weights:
                    weights.append({**common, "scenario": name,
                                    **_sensitivity(values["COMPOSITE"], values[name], policy.top_k)})
            for mode in ("RAW", "EXCLUDED"):
                alerts = mode_alerts[mode]
                reference_alerts = mode_alerts["FLAGGED"]
                incident.append({"evaluation_month": month.isoformat(), "format_key": fmt,
                                 "mode": mode, "reference_mode": "FLAGGED",
                                 "reliability_alert_delta":
                                 alerts.total() - alerts["READY"]
                                 - (reference_alerts.total() - reference_alerts["READY"]),
                                 "reliability_counts": dict(alerts),
                                 "reference_reliability_counts": dict(reference_alerts),
                                 **_sensitivity(mode_scores["FLAGGED"], mode_scores[mode], policy.top_k)})
    return {
        "folds": folds, "weight_sensitivity": weights, "incident_sensitivity": incident,
        "by_mode": {mode: _aggregate([row for row in folds if row["mode"] == mode], policy.top_k)
                    for mode in MODES},
        "by_mode_format": {mode: {
            fmt: _aggregate([row for row in folds if row["mode"] == mode and row["format_key"] == fmt],
                            policy.top_k) for fmt in sorted(cohort_sizes)}
            for mode in MODES},
    }


def trend_sensitivity(months: list[date], books: dict, first_month: date,
                      trend_policy: SeriesPolicy, thresholds: dict[str, Decimal]) -> list[dict]:
    """Measure label sensitivity using the published Trend calculation."""
    configurations = {"PUBLISHED_THRESHOLD": trend_policy, **{
        name: replace(trend_policy, trend_growth_threshold=value)
        for name, value in thresholds.items()
    }}
    counters = defaultdict(Counter)
    first = months.index(first_month)
    for book in books.values():
        facts = book["rows"]
        for field, modes in (("raw_checkouts", ("RAW", "FLAGGED")),
                             ("excluded_checkouts", ("EXCLUDED",))):
            observations = [row[field] for row in facts]
            labels = {name: analyze_series(observations, policy)
                      for name, policy in configurations.items()}
            reference = labels["PUBLISHED_THRESHOLD"]
            for index in range(first, len(months)):
                context = any(row["incident_ids"] for row in facts[max(0, index - 5):index + 1])
                for mode in modes:
                    for name, series in labels.items():
                        bucket = counters[months[index], book["format_key"], mode, name]
                        if mode == "FLAGGED" and context:
                            bucket["suppressed_incident"] += 1
                            continue
                        old, new = reference[index]["trend_label"], series[index]["trend_label"]
                        bucket["considered"] += 1
                        bucket["rising"] += new == "RISING"
                        bucket["falling"] += new == "FALLING"
                        bucket["alert_delta"] += (new in ("RISING", "FALLING")) - (
                            old in ("RISING", "FALLING"))
                        bucket["changed_labels"] += old != new
    return [
        {"evaluation_month": month.isoformat(), "format_key": fmt, "mode": mode,
         "scenario": name, "threshold": str(configurations[name].trend_growth_threshold),
         **{field: counts[field] for field in ("considered", "rising", "falling",
              "alert_delta", "changed_labels", "suppressed_incident")}}
        for (month, fmt, mode, name), counts in sorted(counters.items())
    ]
