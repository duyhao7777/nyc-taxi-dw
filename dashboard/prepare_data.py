"""Prepare geospatial assets (GeoJSON, TopoJSON, centroids) and SQL-reconciled
pre-aggregated CSV/JSON datasets from NYCTaxi_DW for the NYC Taxi dashboards.

Reads database credentials from repo-root .env (never hardcoded).
All SQL queries are strictly READ-ONLY (SELECT only) and match P08/P09/P10/P11 KPI definitions.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pandas as pd
import pyodbc
import shapefile
from pyproj import Transformer

ROOT = Path(__file__).resolve().parent.parent
DATA_SOURCE = ROOT / "data" / "source"
SHP_PATH = DATA_SOURCE / "taxi_zones" / "taxi_zones.shp"
PRJ_PATH = DATA_SOURCE / "taxi_zones" / "taxi_zones.prj"
OUT_DIR = Path(__file__).resolve().parent / "data"


def load_env(env_path: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def get_connection() -> pyodbc.Connection:
    env = load_env(ROOT / ".env")
    server = os.environ.get("DB_SERVER") or f"127.0.0.1,{env.get('MSSQL_PORT', '1433')}"
    database = os.environ.get("DB_NAME") or env.get("DB_NAME", "NYCTaxi_DW")
    password = os.environ.get("MSSQL_SA_PASSWORD") or env.get("MSSQL_SA_PASSWORD", "")
    user = os.environ.get("DB_USER") or "sa"
    preferred = os.environ.get("DB_DRIVER") or env.get("DB_DRIVER", "ODBC Driver 18 for SQL Server")

    installed = pyodbc.drivers()
    driver = preferred
    if driver not in installed:
        for candidate in ("ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server", "SQL Server"):
            if candidate in installed:
                driver = candidate
                break

    conn_str = (
        f"DRIVER={{{driver}}};"
        f"SERVER={server};"
        f"DATABASE={database};"
        f"UID={user};"
        f"PWD={password};"
        "TrustServerCertificate=yes;"
        "Encrypt=no;"
    )
    print(f"[DB] Connecting to {server}/{database} using {driver} ...")
    return pyodbc.connect(conn_str, timeout=30)


def _douglas_peucker(pts: list[tuple[float, float]], tol: float) -> list[tuple[float, float]]:
    if len(pts) <= 4:
        return pts

    def _dist(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
        ax, ay = a
        bx, by = b
        px, py = p
        dx, dy = bx - ax, by - ay
        if dx == 0 and dy == 0:
            return ((px - ax) ** 2 + (py - ay) ** 2) ** 0.5
        t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)
        t = max(0.0, min(1.0, t))
        proj_x = ax + t * dx
        proj_y = ay + t * dy
        return ((px - proj_x) ** 2 + (py - proj_y) ** 2) ** 0.5

    # Iterative stack to avoid recursion limits
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        max_d = -1.0
        idx = lo
        a, b = pts[lo], pts[hi]
        for i in range(lo + 1, hi):
            d = _dist(pts[i], a, b)
            if d > max_d:
                max_d = d
                idx = i
        if max_d > tol:
            keep[idx] = True
            stack.append((lo, idx))
            stack.append((idx, hi))
    result = [p for p, k in zip(pts, keep) if k]
    return result if len(result) >= 4 else pts


def _ring_area_centroid(ring: list[list[float]]) -> tuple[float, float, float]:
    """Signed shoelace area & centroid for a closed lon/lat ring."""
    if len(ring) < 4:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return (0.0, sum(xs) / len(xs), sum(ys) / len(ys))
    twice_a = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(len(ring) - 1):
        x0, y0 = ring[i]
        x1, y1 = ring[i + 1]
        cross = x0 * y1 - x1 * y0
        twice_a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(twice_a) < 1e-12:
        xs = [p[0] for p in ring]
        ys = [p[1] for p in ring]
        return (0.0, sum(xs) / len(xs), sum(ys) / len(ys))
    area = twice_a / 2.0
    return (area, cx / (3.0 * twice_a), cy / (3.0 * twice_a))


def _ensure_ring_closed(pts: list[list[float]]) -> list[list[float]]:
    if pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts


def _group_rings_into_polygons(
    rings_xy: list[list[tuple[float, float]]],
) -> tuple[list[list[list[float]]], bool]:
    """In ESRI shapefiles, outer rings are clockwise (signed area < 0) and holes are CCW (> 0).
    Convert to GeoJSON MultiPolygon/Polygon structure (outer CCW, holes CW).
    """
    # Compute signed area in projected feet (accurate orientation!)
    outer_rings: list[tuple[list[tuple[float, float]], float]] = []
    hole_rings: list[tuple[list[tuple[float, float]], float]] = []
    for r in rings_xy:
        a = 0.0
        for i in range(len(r) - 1):
            a += r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1]
        if a <= 0:
            outer_rings.append((r, abs(a)))
        else:
            hole_rings.append((r, abs(a)))

    if not outer_rings:
        # Fallback: treat largest ring as outer
        all_r = sorted(hole_rings, key=lambda t: -t[1])
        outer_rings = [all_r[0]]
        hole_rings = all_r[1:]

    # Build polygons from outer rings
    polygons: list[list[list[tuple[float, float]]]] = [[o[0]] for o in outer_rings]

    # Assign each hole to the smallest outer ring whose bbox contains the hole's first point
    def bbox(r: list[tuple[float, float]]) -> tuple[float, float, float, float]:
        xs = [p[0] for p in r]
        ys = [p[1] for p in r]
        return (min(xs), min(ys), max(xs), max(ys))

    outer_bboxes = [bbox(o[0]) for o in outer_rings]
    for h, _ in hole_rings:
        hx, hy = h[0]
        candidates = []
        for idx, (bx0, by0, bx1, by1) in enumerate(outer_bboxes):
            if bx0 <= hx <= bx1 and by0 <= hy <= by1:
                candidates.append((outer_rings[idx][1], idx))
        if candidates:
            candidates.sort()
            polygons[candidates[0][1]].append(h)
        else:
            polygons.append([h])

    return polygons, len(polygons) > 1


def build_geospatial_assets() -> None:
    print("[GEO] Reading shapefile:", SHP_PATH)
    t0 = time.time()
    sf = shapefile.Reader(str(SHP_PATH))
    prj = PRJ_PATH.read_text(encoding="utf-8")
    tr = Transformer.from_crs(prj, "EPSG:4326", always_xy=True)

    features: list[dict[str, Any]] = []
    topo_arcs: list[list[list[float]]] = []
    topo_geometries: list[dict[str, Any]] = []
    centroids_rows: list[dict[str, Any]] = []

    # Simplify in feet (projected CRS): 120 ft ~ 36 meters -> crisp NYC blocks, compact files
    SIMPLIFY_TOL_FT = 120.0

    for sr in sf.iterShapeRecords():
        rec = sr.record.as_dict()
        shape = sr.shape
        loc_id = int(rec["LocationID"])
        borough = str(rec["borough"]).strip()
        zone = str(rec["zone"]).strip()

        parts = list(shape.parts) + [len(shape.points)]
        rings_ft: list[list[tuple[float, float]]] = []
        for i in range(len(parts) - 1):
            raw_ring = [(float(x), float(y)) for x, y in shape.points[parts[i] : parts[i + 1]]]
            if len(raw_ring) < 3:
                continue
            if raw_ring[0] != raw_ring[-1]:
                raw_ring.append(raw_ring[0])
            # Douglas-Peucker simplify while keeping ring closed
            simp = _douglas_peucker(raw_ring, SIMPLIFY_TOL_FT)
            if simp[0] != simp[-1]:
                simp.append(simp[0])
            if len(simp) >= 4:
                rings_ft.append(simp)

        polys_ft, is_multi = _group_rings_into_polygons(rings_ft)

        # Transform to WGS84 lon/lat (round to 5 decimals ~ 1.1m accuracy)
        polys_wgs: list[list[list[float]]] = []
        best_area = -1.0
        best_cx, best_cy = 0.0, 0.0
        total_area_sqmi = float(rec.get("Shape_Area", 0.0))

        for poly_idx, poly in enumerate(polys_ft):
            wgs_poly = []
            for r_idx, ring in enumerate(poly):
                xs = [p[0] for p in ring]
                ys = [p[1] for p in ring]
                lons, lats = tr.transform(xs, ys)
                wgs_ring = [[round(float(lo), 5), round(float(la), 5)] for lo, la in zip(lons, lats)]
                wgs_ring = _ensure_ring_closed(wgs_ring)
                # Ensure GeoJSON winding: outer CCW (positive area), hole CW (negative area)
                signed_a, cx, cy = _ring_area_centroid(wgs_ring)
                if r_idx == 0:
                    if signed_a < 0:
                        wgs_ring.reverse()
                    if abs(signed_a) > best_area:
                        best_area = abs(signed_a)
                        best_cx, best_cy = cx, cy
                else:
                    if signed_a > 0:
                        wgs_ring.reverse()
                wgs_poly.append(wgs_ring)
            polys_wgs.append(wgs_poly)

        props = {
            "LocationID": loc_id,
            "location_id": loc_id,
            "zone": zone,
            "borough": borough,
            "centroid_lon": round(best_cx, 6),
            "centroid_lat": round(best_cy, 6),
            "shape_area": round(total_area_sqmi, 8),
        }

        if len(polys_wgs) == 1:
            geom = {"type": "Polygon", "coordinates": polys_wgs[0]}
        else:
            geom = {"type": "MultiPolygon", "coordinates": polys_wgs}

        features.append({
            "type": "Feature",
            "id": loc_id,
            "properties": props,
            "geometry": geom,
        })

        # Build TopoJSON geometry referencing arcs
        if len(polys_wgs) == 1:
            arc_refs = []
            for ring in polys_wgs[0]:
                arc_idx = len(topo_arcs)
                topo_arcs.append(ring)
                arc_refs.append([arc_idx])
            topo_geometries.append({
                "type": "Polygon",
                "id": loc_id,
                "properties": {
                    "LocationID": loc_id,
                    "zone": zone,
                    "borough": borough,
                },
                "arcs": arc_refs,
            })
        else:
            multi_refs = []
            for poly in polys_wgs:
                arc_refs = []
                for ring in poly:
                    arc_idx = len(topo_arcs)
                    topo_arcs.append(ring)
                    arc_refs.append([arc_idx])
                multi_refs.append(arc_refs)
            topo_geometries.append({
                "type": "MultiPolygon",
                "id": loc_id,
                "properties": {
                    "LocationID": loc_id,
                    "zone": zone,
                    "borough": borough,
                },
                "arcs": multi_refs,
            })

        centroids_rows.append({
            "location_id": loc_id,
            "borough": borough,
            "zone": zone,
            "lon": round(best_cx, 6),
            "lat": round(best_cy, 6),
            "shape_area": round(total_area_sqmi, 8),
        })

    geojson = {"type": "FeatureCollection", "features": features}
    topojson = {
        "type": "Topology",
        "objects": {
            "nyc_taxi_zones": {
                "type": "GeometryCollection",
                "geometries": topo_geometries,
            }
        },
        "arcs": topo_arcs,
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    gj_path = OUT_DIR / "nyc_taxi_zones.geojson"
    tj_path = OUT_DIR / "nyc_taxi_zones.topojson"
    ct_path = OUT_DIR / "zone_centroids.csv"

    gj_path.write_text(json.dumps(geojson, separators=(",", ":")), encoding="utf-8")
    tj_path.write_text(json.dumps(topojson, separators=(",", ":")), encoding="utf-8")
    pd.DataFrame(centroids_rows).sort_values("location_id").to_csv(ct_path, index=False, encoding="utf-8")

    print(
        f"[GEO] Done in {time.time()-t0:.2f}s | {len(features)} zones | "
        f"GeoJSON={gj_path.stat().st_size/1024:.0f}KB | TopoJSON={tj_path.stat().st_size/1024:.0f}KB"
    )


def run_sql_to_csv(conn: pyodbc.Connection, name: str, sql: str) -> pd.DataFrame:
    t0 = time.time()
    print(f"[SQL] Running {name} ...")
    df = pd.read_sql(sql, conn)
    out_path = OUT_DIR / f"{name}.csv"
    df.to_csv(out_path, index=False, encoding="utf-8")
    print(f"      -> {out_path.name}: {len(df):,} rows ({time.time()-t0:.1f}s)")
    return df


def extract_sql_aggregations() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_connection()
    try:
        # 1. Monthly coverage + KPI + revenue decomposition (P07/P09 #1b/#8 + P10 MR3/MR4)
        df_monthly = run_sql_to_csv(
            conn,
            "coverage_monthly",
            """
            SELECT
                f.period_key,
                d.year_num,
                d.month_num,
                d.quarter_num,
                COUNT_BIG(f.trip_count) AS trips,
                CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd,
                SUM(CASE WHEN f.passenger_count BETWEEN 1 AND 6
                         THEN CAST(f.passenger_count AS BIGINT) ELSE 0 END) AS valid_passengers,
                SUM(CASE WHEN pg.group_name = N'Unknown'
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS unknown_pax_trips,
                SUM(CASE WHEN db.band_name = N'Invalid'
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS invalid_dist_trips,
                SUM(CASE WHEN f.trip_distance IS NULL OR f.trip_distance <= 0
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS dist_le_zero_trips,
                SUM(CASE WHEN f.trip_distance > 100
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS dist_gt_100_trips,
                SUM(CASE WHEN f.fare_amount IS NULL OR f.fare_amount <= 0
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS fare_le_zero_trips,
                SUM(CASE WHEN f.trip_duration IS NULL OR f.trip_duration < 1
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS duration_lt_1m_trips,
                CAST(SUM(CAST(f.fare_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_fare,
                CAST(SUM(CAST(f.tip_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_tip,
                CAST(SUM(CAST(f.tolls_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_tolls,
                CAST(SUM(CAST(f.mta_tax AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_mta_tax,
                CAST(SUM(CAST(COALESCE(f.extra,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_extra,
                CAST(SUM(CAST(COALESCE(f.improvement_surcharge,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_improvement_surcharge,
                CAST(SUM(CAST(COALESCE(f.congestion_surcharge,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_congestion_surcharge,
                CAST(SUM(CAST(COALESCE(f.airport_fee,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_airport_fee,
                CAST(SUM(CAST(COALESCE(f.cbd_congestion_fee,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_cbd_congestion_fee,
                CAST(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                              THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS card_tip_sum,
                CAST(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                              THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS card_fare_sum,
                SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS card_fare_pos_trips,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                              THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS valid_dist_sum,
                SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS valid_dist_trips,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                               AND f.trip_duration >= 1
                               AND f.trip_distance * 60 <= 100 * f.trip_duration
                              THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END) AS DECIMAL(19,2)) AS speed_dist_sum,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                               AND f.trip_duration >= 1
                               AND f.trip_distance * 60 <= 100 * f.trip_duration
                              THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) AS DECIMAL(19,2)) AS speed_dur_min_sum,
                CAST(SUM(CAST(f.trip_duration AS BIGINT)) AS BIGINT) AS total_duration_min
            FROM dds.fact_trip f
            JOIN dds.dim_date d ON d.date_key = f.date_key
            JOIN dds.dim_passenger_group pg ON pg.passenger_group_key = f.passenger_group_key
            JOIN dds.dim_distance_band db ON db.distance_band_key = f.distance_band_key
            JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
            GROUP BY f.period_key, d.year_num, d.month_num, d.quarter_num
            ORDER BY f.period_key
            """,
        )

        # 2. Borough x Vendor x Month (P09 #2a + P12 + P14 #5b)
        run_sql_to_csv(
            conn,
            "borough_vendor_month",
            """
            SELECT
                f.period_key,
                d.year_num,
                d.month_num,
                COALESCE(pl.borough, N'Unknown') AS pickup_borough,
                v.vendor_code,
                v.vendor_name,
                COUNT_BIG(f.trip_count) AS trips,
                CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd,
                CAST(SUM(CAST(f.fare_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_fare,
                CAST(SUM(CAST(f.tip_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_tip,
                CAST(SUM(CAST(f.tolls_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_tolls,
                CAST(SUM(CAST(COALESCE(f.congestion_surcharge,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_congestion,
                CAST(SUM(CAST(COALESCE(f.airport_fee,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_airport_fee,
                CAST(SUM(CAST(COALESCE(f.cbd_congestion_fee,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_cbd_fee,
                CAST(SUM(CAST(COALESCE(f.extra,0) + COALESCE(f.mta_tax,0) + COALESCE(f.improvement_surcharge,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_other_fees,
                SUM(CASE WHEN f.passenger_count BETWEEN 1 AND 6
                         THEN CAST(f.passenger_count AS BIGINT) ELSE 0 END) AS valid_passengers,
                CAST(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                              THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS card_tip_sum,
                CAST(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                              THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS card_fare_sum,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                               AND f.trip_duration >= 1
                               AND f.trip_distance * 60 <= 100 * f.trip_duration
                              THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END) AS DECIMAL(19,2)) AS speed_dist_sum,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                               AND f.trip_duration >= 1
                               AND f.trip_distance * 60 <= 100 * f.trip_duration
                              THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) AS DECIMAL(19,2)) AS speed_dur_min_sum
            FROM dds.fact_trip f
            JOIN dds.dim_date d ON d.date_key = f.date_key
            JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
            JOIN dds.dim_vendor v ON v.vendor_key = f.vendor_key
            JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
            GROUP BY f.period_key, d.year_num, d.month_num, COALESCE(pl.borough, N'Unknown'), v.vendor_code, v.vendor_name
            ORDER BY f.period_key, pickup_borough, v.vendor_code
            """,
        )

        # 3. Payment x Borough x Month (P09 #3) - grouped by payment_code AND payment_name
        run_sql_to_csv(
            conn,
            "payment_borough_month",
            """
            SELECT
                f.period_key,
                d.year_num,
                d.month_num,
                COALESCE(pl.borough, N'Unknown') AS pickup_borough,
                pt.payment_code,
                pt.payment_name,
                COUNT_BIG(f.trip_count) AS trips,
                CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd
            FROM dds.fact_trip f
            JOIN dds.dim_date d ON d.date_key = f.date_key
            JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
            JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
            GROUP BY f.period_key, d.year_num, d.month_num, COALESCE(pl.borough, N'Unknown'), pt.payment_code, pt.payment_name
            ORDER BY f.period_key, pickup_borough, pt.payment_code
            """,
        )

        # 4. Pickup & Dropoff by Year, Month, Hour, Time Band, Borough (P09 #4a + P14 #5b)
        run_sql_to_csv(
            conn,
            "pickup_dropoff_hour",
            """
            WITH pu AS (
                SELECT
                    d.year_num, d.month_num,
                    t.hour_num, t.time_band, t.time_band_order,
                    COALESCE(pl.borough, N'Unknown') AS borough,
                    COUNT_BIG(*) AS pickup_trips,
                    CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS pickup_revenue,
                    CAST(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                                  THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS card_tip_sum,
                    CAST(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                                  THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS card_fare_sum,
                    CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                                   AND f.trip_duration >= 1
                                   AND f.trip_distance * 60 <= 100 * f.trip_duration
                                  THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END) AS DECIMAL(19,2)) AS speed_dist_sum,
                    CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                                   AND f.trip_duration >= 1
                                   AND f.trip_distance * 60 <= 100 * f.trip_duration
                                  THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) AS DECIMAL(19,2)) AS speed_dur_min_sum
                FROM dds.fact_trip f
                JOIN dds.dim_date d ON d.date_key = f.date_key
                JOIN dds.dim_time t ON t.time_key = f.pickup_time_key
                JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
                JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
                GROUP BY d.year_num, d.month_num, t.hour_num, t.time_band, t.time_band_order, COALESCE(pl.borough, N'Unknown')
            ),
            do_t AS (
                SELECT
                    d.year_num, d.month_num,
                    t.hour_num, t.time_band, t.time_band_order,
                    COALESCE(dl.borough, N'Unknown') AS borough,
                    COUNT_BIG(*) AS dropoff_trips
                FROM dds.fact_trip f
                JOIN dds.dim_date d ON d.date_key = f.dropoff_date_key
                JOIN dds.dim_time t ON t.time_key = f.dropoff_time_key
                JOIN dds.dim_location dl ON dl.location_key = f.do_location_key
                GROUP BY d.year_num, d.month_num, t.hour_num, t.time_band, t.time_band_order, COALESCE(dl.borough, N'Unknown')
            )
            SELECT
                COALESCE(p.year_num, q.year_num) AS year_num,
                COALESCE(p.month_num, q.month_num) AS month_num,
                COALESCE(p.hour_num, q.hour_num) AS hour_num,
                COALESCE(p.time_band, q.time_band) AS time_band,
                COALESCE(p.time_band_order, q.time_band_order) AS time_band_order,
                COALESCE(p.borough, q.borough) AS borough,
                COALESCE(p.pickup_trips, 0) AS pickup_trips,
                COALESCE(q.dropoff_trips, 0) AS dropoff_trips,
                COALESCE(p.pickup_revenue, 0) AS pickup_revenue,
                COALESCE(p.card_tip_sum, 0) AS card_tip_sum,
                COALESCE(p.card_fare_sum, 0) AS card_fare_sum,
                COALESCE(p.speed_dist_sum, 0) AS speed_dist_sum,
                COALESCE(p.speed_dur_min_sum, 0) AS speed_dur_min_sum
            FROM pu p
            FULL OUTER JOIN do_t q
              ON q.year_num = p.year_num AND q.month_num = p.month_num
             AND q.hour_num = p.hour_num AND q.borough = p.borough
            ORDER BY year_num, month_num, hour_num, borough
            """,
        )

        # 5. Pickup & Dropoff by Day of Week & Year (P09 #4b)
        run_sql_to_csv(
            conn,
            "pickup_dropoff_dow",
            """
            WITH pu AS (
                SELECT d.year_num, d.day_of_week, d.is_weekend, COUNT_BIG(*) AS pickup_trips,
                       CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd
                FROM dds.fact_trip f
                JOIN dds.dim_date d ON d.date_key = f.date_key
                GROUP BY d.year_num, d.day_of_week, d.is_weekend
            ),
            do_t AS (
                SELECT d.year_num, d.day_of_week, COUNT_BIG(*) AS dropoff_trips
                FROM dds.fact_trip f
                JOIN dds.dim_date d ON d.date_key = f.dropoff_date_key
                GROUP BY d.year_num, d.day_of_week
            )
            SELECT
                COALESCE(p.year_num, q.year_num) AS year_num,
                COALESCE(p.day_of_week, q.day_of_week) AS day_of_week,
                CASE COALESCE(p.day_of_week, q.day_of_week)
                    WHEN 1 THEN N'Mon' WHEN 2 THEN N'Tue' WHEN 3 THEN N'Wed'
                    WHEN 4 THEN N'Thu' WHEN 5 THEN N'Fri' WHEN 6 THEN N'Sat'
                    WHEN 7 THEN N'Sun'
                END AS day_name,
                COALESCE(p.is_weekend, CASE WHEN q.day_of_week IN (6,7) THEN 1 ELSE 0 END) AS is_weekend,
                COALESCE(p.pickup_trips, 0) AS pickup_trips,
                COALESCE(q.dropoff_trips, 0) AS dropoff_trips,
                COALESCE(p.revenue_usd, 0) AS revenue_usd
            FROM pu p
            FULL OUTER JOIN do_t q ON q.year_num = p.year_num AND q.day_of_week = p.day_of_week
            ORDER BY year_num, day_of_week
            """,
        )

        # 6. Passenger Group x Rate Code x Distance Band (P09 #5)
        run_sql_to_csv(
            conn,
            "passenger_rate_distance",
            """
            SELECT
                d.year_num,
                pg.group_order,
                pg.group_name AS passenger_group,
                rc.rate_code_id,
                rc.rate_code_name,
                db.band_order,
                db.band_name AS distance_band,
                COUNT_BIG(f.trip_count) AS trips,
                CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd,
                CAST(SUM(CASE WHEN db.band_name <> N'Invalid'
                              THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS valid_dist_sum,
                SUM(CASE WHEN db.band_name <> N'Invalid' THEN CAST(1 AS BIGINT) ELSE 0 END) AS valid_dist_trips
            FROM dds.fact_trip f
            JOIN dds.dim_date d ON d.date_key = f.date_key
            JOIN dds.dim_passenger_group pg ON pg.passenger_group_key = f.passenger_group_key
            JOIN dds.dim_rate_code rc ON rc.rate_code_key = f.rate_code_key
            JOIN dds.dim_distance_band db ON db.distance_band_key = f.distance_band_key
            GROUP BY d.year_num, pg.group_order, pg.group_name, rc.rate_code_id, rc.rate_code_name, db.band_order, db.band_name
            ORDER BY d.year_num, pg.group_order, rc.rate_code_id, db.band_order
            """,
        )

        # 7. Rate Code metrics by Year & Month (P10 MR1a + MR2c)
        run_sql_to_csv(
            conn,
            "rate_code_month",
            """
            SELECT
                f.period_key,
                d.year_num,
                d.month_num,
                rc.rate_code_id,
                rc.rate_code_name,
                COUNT_BIG(f.trip_count) AS trips,
                CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd,
                CAST(SUM(CAST(f.fare_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_fare,
                CAST(SUM(CAST(f.tip_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_tip,
                CAST(SUM(CAST(f.tolls_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_tolls,
                CAST(SUM(CAST(COALESCE(f.cbd_congestion_fee,0) AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS sum_cbd_fee,
                SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS card_fare_pos_trips,
                CAST(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                              THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS card_tip_sum,
                CAST(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                              THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS card_fare_sum,
                SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                          AND f.trip_duration >= 1
                          AND f.trip_distance * 60 <= 100 * f.trip_duration
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS speed_valid_trips,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                               AND f.trip_duration >= 1
                               AND f.trip_distance * 60 <= 100 * f.trip_duration
                              THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END) AS DECIMAL(19,2)) AS speed_dist_sum,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                               AND f.trip_duration >= 1
                               AND f.trip_distance * 60 <= 100 * f.trip_duration
                              THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) AS DECIMAL(19,2)) AS speed_dur_min_sum,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                              THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END) AS DECIMAL(19,2)) AS valid_dist_sum,
                SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                         THEN CAST(1 AS BIGINT) ELSE 0 END) AS valid_dist_trips
            FROM dds.fact_trip f
            JOIN dds.dim_date d ON d.date_key = f.date_key
            JOIN dds.dim_rate_code rc ON rc.rate_code_key = f.rate_code_key
            JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
            GROUP BY f.period_key, d.year_num, d.month_num, rc.rate_code_id, rc.rate_code_name
            ORDER BY f.period_key, rc.rate_code_id
            """,
        )

        # 8. Zone Pickup & Dropoff by Year/Month (P13 / MR5a spatial map)
        run_sql_to_csv(
            conn,
            "zone_pickup_dropoff_year",
            """
            WITH pu AS (
                SELECT d.year_num, l.location_id, l.borough, l.zone, l.service_zone,
                       COUNT_BIG(*) AS pickup_trips,
                       CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS pickup_revenue
                FROM dds.fact_trip f
                JOIN dds.dim_date d ON d.date_key = f.date_key
                JOIN dds.dim_location l ON l.location_key = f.pu_location_key
                GROUP BY d.year_num, l.location_id, l.borough, l.zone, l.service_zone
            ),
            do_t AS (
                SELECT d.year_num, l.location_id, l.borough, l.zone, l.service_zone,
                       COUNT_BIG(*) AS dropoff_trips,
                       CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS dropoff_revenue
                FROM dds.fact_trip f
                JOIN dds.dim_date d ON d.date_key = f.date_key
                JOIN dds.dim_location l ON l.location_key = f.do_location_key
                GROUP BY d.year_num, l.location_id, l.borough, l.zone, l.service_zone
            )
            SELECT
                COALESCE(p.year_num, q.year_num) AS year_num,
                COALESCE(p.location_id, q.location_id) AS location_id,
                COALESCE(p.borough, q.borough) AS borough,
                COALESCE(p.zone, q.zone) AS zone,
                COALESCE(p.service_zone, q.service_zone) AS service_zone,
                COALESCE(p.pickup_trips, 0) AS pickup_trips,
                COALESCE(p.pickup_revenue, 0) AS pickup_revenue,
                COALESCE(q.dropoff_trips, 0) AS dropoff_trips,
                COALESCE(q.dropoff_revenue, 0) AS dropoff_revenue
            FROM pu p
            FULL OUTER JOIN do_t q ON q.year_num = p.year_num AND q.location_id = p.location_id
            ORDER BY year_num, pickup_trips DESC
            """,
        )

        # 9. Top-N Routes (Known zones: exclude -1, 264, 265) overall and per year (P09 #7b + P13)
        run_sql_to_csv(
            conn,
            "top_routes_known",
            """
            SELECT TOP 100
                ROW_NUMBER() OVER (ORDER BY COUNT_BIG(f.trip_count) DESC, SUM(CAST(f.total_amount AS DECIMAL(19,4))) DESC) AS route_rank,
                pl.location_id AS pu_location_id,
                pl.borough AS pu_borough,
                pl.zone AS pu_zone,
                dl.location_id AS do_location_id,
                dl.borough AS do_borough,
                dl.zone AS do_zone,
                COUNT_BIG(f.trip_count) AS trips,
                CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd,
                CAST(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                              THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END)
                     / NULLIF(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                                       THEN CAST(1 AS BIGINT) ELSE 0 END), 0) AS DECIMAL(10,2)) AS avg_distance_mi,
                CAST(AVG(CAST(f.trip_duration AS FLOAT)) AS DECIMAL(10,2)) AS avg_duration_min
            FROM dds.fact_trip f
            JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
            JOIN dds.dim_location dl ON dl.location_key = f.do_location_key
            WHERE pl.location_id NOT IN (-1, 264, 265)
              AND dl.location_id NOT IN (-1, 264, 265)
            GROUP BY pl.location_id, pl.borough, pl.zone, dl.location_id, dl.borough, dl.zone
            ORDER BY trips DESC, revenue_usd DESC
            """,
        )

        # 10. Top-N Routes by Year (Top 50 each year)
        run_sql_to_csv(
            conn,
            "top_routes_by_year",
            """
            WITH r AS (
                SELECT
                    d.year_num,
                    pl.location_id AS pu_location_id,
                    pl.borough AS pu_borough,
                    pl.zone AS pu_zone,
                    dl.location_id AS do_location_id,
                    dl.borough AS do_borough,
                    dl.zone AS do_zone,
                    COUNT_BIG(f.trip_count) AS trips,
                    CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd,
                    ROW_NUMBER() OVER (
                        PARTITION BY d.year_num
                        ORDER BY COUNT_BIG(f.trip_count) DESC, SUM(CAST(f.total_amount AS DECIMAL(19,4))) DESC
                    ) AS route_rank
                FROM dds.fact_trip f
                JOIN dds.dim_date d ON d.date_key = f.date_key
                JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
                JOIN dds.dim_location dl ON dl.location_key = f.do_location_key
                WHERE pl.location_id NOT IN (-1, 264, 265)
                  AND dl.location_id NOT IN (-1, 264, 265)
                GROUP BY d.year_num, pl.location_id, pl.borough, pl.zone, dl.location_id, dl.borough, dl.zone
            )
            SELECT * FROM r WHERE route_rank <= 50 ORDER BY year_num, route_rank
            """,
        )

        # 11. Top-20 Routes ALL zones (including 264/265/-1 for transparency with #7a)
        run_sql_to_csv(
            conn,
            "top_routes_all",
            """
            SELECT TOP 20
                ROW_NUMBER() OVER (ORDER BY COUNT_BIG(f.trip_count) DESC, SUM(CAST(f.total_amount AS DECIMAL(19,4))) DESC) AS route_rank,
                pl.location_id AS pu_location_id,
                pl.borough AS pu_borough,
                pl.zone AS pu_zone,
                dl.location_id AS do_location_id,
                dl.borough AS do_borough,
                dl.zone AS do_zone,
                COUNT_BIG(f.trip_count) AS trips,
                CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd
            FROM dds.fact_trip f
            JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
            JOIN dds.dim_location dl ON dl.location_key = f.do_location_key
            GROUP BY pl.location_id, pl.borough, pl.zone, dl.location_id, dl.borough, dl.zone
            ORDER BY trips DESC, revenue_usd DESC
            """,
        )

        # 12. Daily trips & passengers (P09 #1c)
        run_sql_to_csv(
            conn,
            "daily_summary",
            """
            SELECT
                d.full_date,
                d.year_num,
                d.month_num,
                d.day_num,
                d.day_of_week,
                d.is_weekend,
                COUNT_BIG(f.trip_count) AS trips,
                CAST(SUM(CAST(f.total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2)) AS revenue_usd,
                SUM(CASE WHEN f.passenger_count BETWEEN 1 AND 6
                         THEN CAST(f.passenger_count AS BIGINT) ELSE 0 END) AS valid_passengers
            FROM dds.fact_trip f
            JOIN dds.dim_date d ON d.date_key = f.date_key
            GROUP BY d.full_date, d.year_num, d.month_num, d.day_num, d.day_of_week, d.is_weekend
            ORDER BY d.full_date
            """,
        )

        # 13. ETL Batch / Reject statistics (for Data Quality context page)
        run_sql_to_csv(
            conn,
            "etl_batch_summary",
            """
            SELECT
                period_key,
                layer,
                target_table,
                status,
                rows_read,
                rows_loaded,
                rows_rejected,
                start_time,
                end_time,
                message
            FROM meta.etl_batch
            WHERE target_table IN (N'stg.yellow_trip', N'dds.fact_trip') AND status = N'Success'
            ORDER BY period_key, layer
            """,
        )

        # 14. Reconcile summary JSON (fact_trip vs stg.yellow_trip)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT COUNT_BIG(*), CAST(SUM(CAST(total_amount AS DECIMAL(19,4))) AS DECIMAL(19,2))
            FROM stg.yellow_trip
            """
        )
        stg_trips, stg_rev = cur.fetchone()
        fact_trips = int(df_monthly["trips"].sum())
        fact_rev = round(float(df_monthly["revenue_usd"].sum()), 2)

        cur.execute("SELECT COUNT_BIG(*) FROM stg.yellow_trip_reject")
        rej_rows = int(cur.fetchone()[0])

        reconcile = {
            "loaded_periods": int(len(df_monthly)),
            "min_period": str(df_monthly["period_key"].min()),
            "max_period": str(df_monthly["period_key"].max()),
            "fact_trips": fact_trips,
            "staging_trips": int(stg_trips),
            "rejected_rows": rej_rows,
            "source_rows_total": int(stg_trips) + rej_rows,
            "fact_revenue_usd": fact_rev,
            "staging_revenue_usd": float(stg_rev),
            "reconcile_status": (
                "PASS"
                if fact_trips == int(stg_trips) and abs(fact_rev - float(stg_rev)) < 0.01
                else "FAIL"
            ),
            "valid_passengers": int(df_monthly["valid_passengers"].sum()),
            "unknown_pax_trips": int(df_monthly["unknown_pax_trips"].sum()),
            "invalid_dist_trips": int(df_monthly["invalid_dist_trips"].sum()),
            "avg_rev_per_trip": round(fact_rev / fact_trips, 2) if fact_trips else 0.0,
            "tip_rate_card_pct": round(
                100.0 * float(df_monthly["card_tip_sum"].sum()) / float(df_monthly["card_fare_sum"].sum()), 2
            ),
            "avg_speed_mph": round(
                float(df_monthly["speed_dist_sum"].sum()) / (float(df_monthly["speed_dur_min_sum"].sum()) / 60.0), 2
            ),
            "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        (OUT_DIR / "reconcile_summary.json").write_text(json.dumps(reconcile, indent=2), encoding="utf-8")
        print("[RECONCILE]", json.dumps(reconcile, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    build_geospatial_assets()
    extract_sql_aggregations()
