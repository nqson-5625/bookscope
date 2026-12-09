"""Pure time-series calculations; missing observations never become zero."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN


SCALE = Decimal("0.000001")
MAD_SCALE = Decimal("1.4826")


@dataclass(frozen=True)
class SeriesPolicy:
    minimum_history_months: int
    maximum_history_months: int
    robust_z_threshold: Decimal
    trend_growth_threshold: Decimal
    min_absolute_change: int
    min_activity: int
    anomaly_min_absolute_delta: int


def load_policy(config: dict, kind: str) -> SeriesPolicy:
    if kind not in ("overview", "book"):
        raise ValueError(f"unknown series kind: {kind}")
    item = config[kind]
    policy = SeriesPolicy(
        minimum_history_months=config["minimum_history_months"],
        maximum_history_months=config["maximum_history_months"],
        robust_z_threshold=Decimal(config["robust_z_threshold"]),
        trend_growth_threshold=Decimal(config["trend_growth_threshold"]),
        min_absolute_change=item["min_absolute_change"],
        min_activity=item["min_activity"],
        anomaly_min_absolute_delta=item["anomaly_min_absolute_delta"],
    )
    if (type(policy.minimum_history_months) is not int
            or type(policy.maximum_history_months) is not int
            or policy.minimum_history_months < 6
            or policy.maximum_history_months < policy.minimum_history_months
            or not policy.robust_z_threshold.is_finite()
            or policy.robust_z_threshold <= 0
            or not policy.trend_growth_threshold.is_finite()
            or policy.trend_growth_threshold < 0
            or any(type(value) is not int or value < 0 for value in (
                policy.min_absolute_change, policy.min_activity,
                policy.anomaly_min_absolute_delta))):
        raise ValueError("invalid trend analysis policy")
    return policy


def _median(values: list[int] | list[Decimal]) -> Decimal:
    ordered = sorted(Decimal(value) for value in values)
    middle = len(ordered) // 2
    return (ordered[middle] if len(ordered) % 2
            else (ordered[middle - 1] + ordered[middle]) / 2)


def analyze_series(values: list[int | None], policy: SeriesPolicy) -> list[dict]:
    """Use only prior calendar-adjacent observations for each month's baseline."""
    if any(value is not None and (type(value) is not int or value < 0) for value in values):
        raise ValueError("checkouts must be nonnegative integers or missing")
    rows = []
    for index, current in enumerate(values):
        prior = []
        for past in reversed(values[max(0, index - policy.maximum_history_months):index]):
            if past is None:
                break
            prior.append(past)
        row = {
            "growth_3m": None, "growth_status": "INSUFFICIENT_HISTORY",
            "trend_label": "INSUFFICIENT_HISTORY", "history_months": len(prior),
            "baseline_median": None, "baseline_mad": None,
            "robust_z": None, "anomaly_status": "INSUFFICIENT_HISTORY",
        }
        if current is None:
            row.update(growth_status="MISSING", trend_label="MISSING",
                       anomaly_status="MISSING")
            rows.append(row)
            continue

        # A growth comparison is six actual consecutive calendar months.
        window = values[index - 5:index + 1] if index >= 5 else []
        if len(window) == 6 and all(value is not None for value in window):
            previous = sum(window[:3])
            recent = sum(window[3:])
            if previous == 0:
                row["growth_status"] = "NEW_ACTIVITY" if recent else "NO_ACTIVITY"
                row["trend_label"] = ("NO_ACTIVITY" if recent == 0 else
                                      "LOW_VOLUME" if recent < policy.min_activity
                                      else "NEW_ACTIVITY")
            else:
                growth = ((Decimal(recent) - Decimal(previous)) / Decimal(previous)
                          ).quantize(SCALE, rounding=ROUND_HALF_EVEN)
                row["growth_3m"] = growth
                row["growth_status"] = "OK"
                if max(recent, previous) < policy.min_activity:
                    row["trend_label"] = "LOW_VOLUME"
                elif abs(recent - previous) < policy.min_absolute_change:
                    row["trend_label"] = "STABLE"
                elif growth >= policy.trend_growth_threshold:
                    row["trend_label"] = "RISING"
                elif growth <= -policy.trend_growth_threshold:
                    row["trend_label"] = "FALLING"
                else:
                    row["trend_label"] = "STABLE"

        if len(prior) >= policy.minimum_history_months:
            median = _median(prior)
            mad = _median([abs(Decimal(value) - median) for value in prior])
            row["baseline_median"], row["baseline_mad"] = median, mad
            if mad == 0:
                row["anomaly_status"] = "ZERO_MAD"
            else:
                z = ((Decimal(current) - median) / (MAD_SCALE * mad)
                     ).quantize(SCALE, rounding=ROUND_HALF_EVEN)
                row["robust_z"] = z
                row["anomaly_status"] = (
                    "HIGH" if z > policy.robust_z_threshold
                    and Decimal(current) - median >= policy.anomaly_min_absolute_delta
                    else "LOW" if z < -policy.robust_z_threshold
                    and median - Decimal(current) >= policy.anomaly_min_absolute_delta
                    else "NONE"
                )
        rows.append(row)
    return rows
