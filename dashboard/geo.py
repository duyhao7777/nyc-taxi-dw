"""Geospatial helper utilities for NYC Taxi Zone Choropleth & Route Arc maps."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent / "data"
GEOJSON_PATH = DATA_DIR / "nyc_taxi_zones.geojson"
TOPOJSON_PATH = DATA_DIR / "nyc_taxi_zones.topojson"
CENTROIDS_PATH = DATA_DIR / "zone_centroids.csv"

BOROUGH_COLORS = {
    "Manhattan": "#1E3A5F",
    "Queens": "#F5B700",
    "Brooklyn": "#2563EB",
    "Bronx": "#10B981",
    "Staten Island": "#7C3AED",
    "EWR": "#E66C37",
    "Unknown": "#94A3B8",
    "N/A": "#CBD5E1",
}


def load_geojson() -> dict[str, Any]:
    return json.loads(GEOJSON_PATH.read_text(encoding="utf-8"))


def load_centroids() -> pd.DataFrame:
    return pd.read_csv(CENTROIDS_PATH)


def build_routes_with_coords(routes_df: pd.DataFrame, centroids_df: pd.DataFrame) -> pd.DataFrame:
    """Attach pickup and dropoff WGS84 centroid coordinates to route rows."""
    c_pu = centroids_df.rename(
        columns={"location_id": "pu_location_id", "lon": "pu_lon", "lat": "pu_lat"}
    )[["pu_location_id", "pu_lon", "pu_lat"]]
    c_do = centroids_df.rename(
        columns={"location_id": "do_location_id", "lon": "do_lon", "lat": "do_lat"}
    )[["do_location_id", "do_lon", "do_lat"]]
    merged = routes_df.merge(c_pu, on="pu_location_id", how="left").merge(
        c_do, on="do_location_id", how="left"
    )
    return merged.dropna(subset=["pu_lon", "pu_lat", "do_lon", "do_lat"])


def build_zone_geojson_with_metrics(
    geojson: dict[str, Any], zone_df: pd.DataFrame, metric_col: str
) -> dict[str, Any]:
    """Return a copy of GeoJSON with joined metric & normalized intensity [0, 1] for PyDeck."""
    lookup = zone_df.set_index("location_id").to_dict(orient="index")
    max_val = float(zone_df[metric_col].max()) if len(zone_df) and zone_df[metric_col].max() > 0 else 1.0

    out_features = []
    for feat in geojson["features"]:
        props = dict(feat["properties"])
        lid = int(props["LocationID"])
        row = lookup.get(lid)
        if row:
            pu_t = int(row.get("pickup_trips", 0))
            do_t = int(row.get("dropoff_trips", 0))
            pu_r = float(row.get("pickup_revenue", 0.0))
            do_r = float(row.get("dropoff_revenue", 0.0))
            val = float(row.get(metric_col, 0.0))
        else:
            pu_t = do_t = 0
            pu_r = do_r = val = 0.0

        # Square-root scale so secondary zones outside Midtown stay clearly visible
        ratio = min(1.0, max(0.0, (val / max_val) ** 0.5)) if max_val > 0 else 0.0
        props.update(
            {
                "pickup_trips": pu_t,
                "dropoff_trips": do_t,
                "pickup_revenue": round(pu_r, 2),
                "dropoff_revenue": round(do_r, 2),
                "metric_val": round(val, 2),
                "metric_ratio": round(ratio, 4),
            }
        )
        out_features.append(
            {
                "type": "Feature",
                "id": lid,
                "properties": props,
                "geometry": feat["geometry"],
            }
        )
    return {"type": "FeatureCollection", "features": out_features}
