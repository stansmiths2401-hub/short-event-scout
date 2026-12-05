"""Pure statistical outlier calculation using Rolling Median & Time Priority weights."""

from typing import Dict, List

import pandas as pd

from src.config import (
    ROLLING_MEDIAN_MIN_PERIODS,
    ROLLING_MEDIAN_WINDOW,
    classify_age_days,
)


def compute_channel_outliers(
    records: List[Dict],
    min_outlier: float,
    min_views: int,
) -> pd.DataFrame:
    """
    Compute fair historical Outlier scores for a single channel's Shorts using
    centered Rolling Median (window=41), then filter by Outlier & Views thresholds.
    """
    if len(records) < 5:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    overall_median = float(df["views"].median())
    if overall_median <= 0:
        return pd.DataFrame()

    rolling_med = (
        df["views"]
        .rolling(
            window=ROLLING_MEDIAN_WINDOW,
            min_periods=ROLLING_MEDIAN_MIN_PERIODS,
            center=True,
        )
        .median()
        .fillna(overall_median)
        .replace(0, overall_median)
    )

    df["rolling_median"] = rolling_med.astype(int)
    df["outlier_score"] = (df["views"] / rolling_med).round(2)

    filtered = df[
        (df["outlier_score"] >= float(min_outlier))
        & (df["views"] >= int(min_views))
    ].copy()

    return filtered


def apply_time_priority_ranking(df: pd.DataFrame) -> pd.DataFrame:
    """Assign time-priority zones & weighted priority score (P1: 60-180d gets 1.5x)."""
    if df.empty:
        return df

    out = df.copy()
    zone_codes = []
    zone_labels = []
    priority_scores = []

    for _, row in out.iterrows():
        age = int(row.get("age_days", -1))
        spec = classify_age_days(age)
        zone_codes.append(spec.code)
        zone_labels.append(spec.label)
        priority_scores.append(round(float(row["outlier_score"]) * spec.weight, 2))

    out["zone_code"] = zone_codes
    out["zone_label"] = zone_labels
    out["priority_score"] = priority_scores

    # Push P1 (60-180d) to the top, followed by P2 (180-540d)
    zone_order = {"P1": 0, "P2": 1, "RECENT": 2, "OLD": 3, "UNKNOWN": 4}
    out["_sort_tier"] = out["zone_code"].map(zone_order).fillna(5)
    out = (
        out.sort_values(
            by=["_sort_tier", "priority_score", "views"],
            ascending=[True, False, False],
        )
        .drop(columns=["_sort_tier"])
        .reset_index(drop=True)
    )
    return out
