"""Simple view-based filtering and time-window classification."""

from typing import Dict, List

import pandas as pd

from src.config import classify_age_days


def filter_shorts_by_views(records: List[Dict], min_views: int) -> pd.DataFrame:
    """Keep Shorts meeting min_views threshold and sort strictly by views descending."""
    if not records:
        return pd.DataFrame()

    df = pd.DataFrame(records)
    filtered = df[df["views"] >= int(min_views)].copy()
    if filtered.empty:
        return filtered

    return filtered.sort_values(by="views", ascending=False).reset_index(drop=True)


def tag_zones_and_sort_by_views(df: pd.DataFrame) -> pd.DataFrame:
    """Tag time-window zones (P1/P2/Mới/Cũ) and sort strictly by views descending."""
    if df.empty:
        return df

    out = df.copy()
    zone_codes = []
    zone_labels = []

    for _, row in out.iterrows():
        age = int(row.get("age_days", -1))
        spec = classify_age_days(age)
        zone_codes.append(spec.code)
        zone_labels.append(spec.label)

    out["zone_code"] = zone_codes
    out["zone_label"] = zone_labels

    return out.sort_values(by=["views", "age_days"], ascending=[False, True]).reset_index(drop=True)
