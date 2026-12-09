"""Versioned, calendar-aware trend and robust anomaly analysis of published Gold."""

from .analysis import SeriesPolicy, analyze_series, load_policy

__all__ = ["SeriesPolicy", "analyze_series", "load_policy"]
