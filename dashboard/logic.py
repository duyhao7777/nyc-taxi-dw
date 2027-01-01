"""Shared KPI computation and formatting helpers aligned with P08/P09/P10/P11."""

from __future__ import annotations

import pandas as pd


def safe_div(num: float, den: float, scale: float = 1.0) -> float:
    return (float(num) / float(den) * scale) if den else 0.0


def fmt_int(val: float | int) -> str:
    return f"{int(round(val)):,}"


def fmt_usd_short(val: float) -> str:
    v = float(val)
    if abs(v) >= 1_000_000_000:
        return f"${v / 1_000_000_000:,.2f}B"
    if abs(v) >= 1_000_000:
        return f"${v / 1_000_000:,.2f}M"
    if abs(v) >= 1_000:
        return f"${v / 1_000:,.1f}K"
    return f"${v:,.2f}"


def fmt_trips_short(val: float | int) -> str:
    v = float(val)
    if abs(v) >= 1_000_000:
        return f"{v / 1_000_000:,.2f}M"
    if abs(v) >= 1_000:
        return f"{v / 1_000:,.1f}K"
    return f"{v:,.0f}"


def compute_mom_yoy(df_monthly: pd.DataFrame) -> pd.DataFrame:
    """Compute exact MoM% and YoY% dynamically from a period_key-sorted monthly table."""
    df = df_monthly.copy().sort_values(["year_num", "month_num"]).reset_index(drop=True)
    df["month_date"] = pd.to_datetime(df["period_key"] + "-01")
    df["revenue_per_trip"] = df.apply(lambda r: safe_div(r["revenue_usd"], r["trips"]), axis=1)
    df["avg_fare"] = df.apply(lambda r: safe_div(r["sum_fare"], r["trips"]), axis=1)
    df["avg_tip"] = df.apply(lambda r: safe_div(r["sum_tip"], r["trips"]), axis=1)
    df["avg_tolls"] = df.apply(lambda r: safe_div(r["sum_tolls"], r["trips"]), axis=1)
    df["avg_cbd_fee"] = df.apply(lambda r: safe_div(r["sum_cbd_congestion_fee"], r["trips"]), axis=1)
    df["sum_total_surcharge"] = (
        df["sum_extra"]
        + df["sum_improvement_surcharge"]
        + df["sum_congestion_surcharge"]
        + df["sum_airport_fee"]
        + df["sum_cbd_congestion_fee"]
    )
    df["avg_surcharges"] = df.apply(lambda r: safe_div(r["sum_total_surcharge"], r["trips"]), axis=1)
    df["avg_mta_tax"] = df.apply(lambda r: safe_div(r["sum_mta_tax"], r["trips"]), axis=1)
    df["tip_rate_card_pct"] = df.apply(
        lambda r: safe_div(r["card_tip_sum"], r["card_fare_sum"], 100.0), axis=1
    )
    df["avg_speed_mph"] = df.apply(
        lambda r: safe_div(r["speed_dist_sum"], r["speed_dur_min_sum"] / 60.0), axis=1
    )
    df["avg_dist_valid_mi"] = df.apply(
        lambda r: safe_div(r["valid_dist_sum"], r["valid_dist_trips"]), axis=1
    )
    df["unknown_pax_pct"] = df.apply(
        lambda r: safe_div(r["unknown_pax_trips"], r["trips"], 100.0), axis=1
    )
    df["invalid_dist_pct"] = df.apply(
        lambda r: safe_div(r["invalid_dist_trips"], r["trips"], 100.0), axis=1
    )

    lookup = df.set_index("month_date")
    for col, out_prefix in [("trips", "trips"), ("revenue_usd", "revenue"), ("revenue_per_trip", "rpt")]:
        mom_vals = []
        yoy_vals = []
        for _, r in df.iterrows():
            pm_dt = r["month_date"] - pd.DateOffset(months=1)
            py_dt = r["month_date"] - pd.DateOffset(years=1)
            if pm_dt in lookup.index and lookup.loc[pm_dt, col] != 0:
                prev = float(lookup.loc[pm_dt, col])
                mom_vals.append((float(r[col]) - prev) / prev * 100.0)
            else:
                mom_vals.append(None)
            if py_dt in lookup.index and lookup.loc[py_dt, col] != 0:
                prev_y = float(lookup.loc[py_dt, col])
                yoy_vals.append((float(r[col]) - prev_y) / prev_y * 100.0)
            else:
                yoy_vals.append(None)
        df[f"{out_prefix}_mom_pct"] = mom_vals
        df[f"{out_prefix}_yoy_pct"] = yoy_vals

    return df


def filter_known_zones(df: pd.DataFrame, loc_col: str = "location_id") -> pd.DataFrame:
    return df[~df[loc_col].isin([-1, 264, 265])].copy()
