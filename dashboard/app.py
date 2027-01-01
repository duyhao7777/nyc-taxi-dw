"""NYC Yellow Taxi Data Warehouse (2024-2025) — Interactive BI Dashboard (P12, P13, P14).

Run:
    streamlit run dashboard/app.py
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import pydeck as pdk
import streamlit as st
from plotly.subplots import make_subplots

from geo import (
    BOROUGH_COLORS,
    build_routes_with_coords,
    build_zone_geojson_with_metrics,
    load_centroids,
    load_geojson,
)
from logic import (
    compute_mom_yoy,
    filter_known_zones,
    fmt_int,
    fmt_trips_short,
    fmt_usd_short,
    safe_div,
)

DATA_DIR = Path(__file__).resolve().parent / "data"

st.set_page_config(
    page_title="NYC Yellow Taxi DW — Dashboard BI (2024–2025)",
    page_icon="🚕",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ---------------------------------------------------------------------------
# Custom CSS — NYC Taxi Executive Palette (Navy #0F172A + Taxi Gold #F5B700)
# ---------------------------------------------------------------------------
st.markdown(
    """
    <style>
      .stApp { background-color: #F1F5F9; }
      .hero-banner {
        background: linear-gradient(90deg, #0F172A 0%, #1E3A5F 100%);
        border-bottom: 4px solid #F5B700;
        border-radius: 10px;
        padding: 18px 24px;
        margin-bottom: 18px;
        color: #FFFFFF;
      }
      .hero-title {
        font-size: 24px;
        font-weight: 700;
        color: #F5B700;
        margin: 0;
      }
      .hero-sub {
        font-size: 13px;
        color: #CBD5E1;
        margin-top: 4px;
      }
      .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-top: 4px solid #1E3A5F;
        border-radius: 10px;
        padding: 14px 16px;
        box-shadow: 0 1px 3px rgba(15,23,42,0.06);
      }
      .kpi-card.gold { border-top-color: #F5B700; }
      .kpi-card.green { border-top-color: #10B981; }
      .kpi-card.blue { border-top-color: #2563EB; }
      .kpi-card.purple { border-top-color: #7C3AED; }
      .kpi-card.red { border-top-color: #DC2626; }
      .kpi-label {
        font-size: 11px;
        font-weight: 600;
        color: #64748B;
        text-transform: uppercase;
        letter-spacing: 0.4px;
      }
      .kpi-val {
        font-size: 24px;
        font-weight: 700;
        color: #0F172A;
        margin-top: 4px;
      }
      .kpi-sub {
        font-size: 11px;
        color: #475569;
        margin-top: 2px;
      }
      .section-note {
        background: #FFFFFF;
        border-left: 4px solid #F5B700;
        border-radius: 6px;
        padding: 10px 14px;
        font-size: 12.5px;
        color: #334155;
        margin-bottom: 12px;
      }
    </style>
    """,
    unsafe_allow_html=True,
)


def kpi_html(label: str, value: str, sub: str = "", cls: str = "") -> str:
    return (
        f'<div class="kpi-card {cls}">'
        f'<div class="kpi-label">{label}</div>'
        f'<div class="kpi-val">{value}</div>'
        f'<div class="kpi-sub">{sub}</div>'
        f"</div>"
    )


# ---------------------------------------------------------------------------
# Cached data loaders
# ---------------------------------------------------------------------------
@st.cache_data
def load_all_data() -> dict:
    data = {
        "monthly": pd.read_csv(DATA_DIR / "coverage_monthly.csv"),
        "bvm": pd.read_csv(DATA_DIR / "borough_vendor_month.csv", keep_default_na=False, na_values=[""]),
        "pay": pd.read_csv(DATA_DIR / "payment_borough_month.csv", keep_default_na=False, na_values=[""]),
        "hour": pd.read_csv(DATA_DIR / "pickup_dropoff_hour.csv", keep_default_na=False, na_values=[""]),
        "dow": pd.read_csv(DATA_DIR / "pickup_dropoff_dow.csv"),
        "prd": pd.read_csv(DATA_DIR / "passenger_rate_distance.csv"),
        "rcm": pd.read_csv(DATA_DIR / "rate_code_month.csv"),
        "zone_yr": pd.read_csv(DATA_DIR / "zone_pickup_dropoff_year.csv", keep_default_na=False, na_values=[""]),
        "routes_known": pd.read_csv(DATA_DIR / "top_routes_known.csv", keep_default_na=False, na_values=[""]),
        "routes_yr": pd.read_csv(DATA_DIR / "top_routes_by_year.csv", keep_default_na=False, na_values=[""]),
        "routes_all": pd.read_csv(DATA_DIR / "top_routes_all.csv", keep_default_na=False, na_values=[""]),
        "daily": pd.read_csv(DATA_DIR / "daily_summary.csv"),
        "etl": pd.read_csv(DATA_DIR / "etl_batch_summary.csv"),
        "reconcile": json.loads((DATA_DIR / "reconcile_summary.json").read_text(encoding="utf-8")),
        "geojson": load_geojson(),
        "centroids": load_centroids(),
    }
    data["monthly"] = compute_mom_yoy(data["monthly"])
    data["daily"]["full_date"] = pd.to_datetime(data["daily"]["full_date"])
    return data


if not (DATA_DIR / "reconcile_summary.json").exists():
    st.error("Chưa có dữ liệu tổng hợp tại `dashboard/data/`. Hãy chạy: `python dashboard/prepare_data.py`")
    st.stop()

D = load_all_data()
REC = D["reconcile"]

# ---------------------------------------------------------------------------
# Sidebar Global Filters
# ---------------------------------------------------------------------------
st.sidebar.markdown("## 🚕 Bộ lọc chung")
all_years = sorted(D["monthly"]["year_num"].unique().tolist())
sel_years = st.sidebar.multiselect("Năm dữ liệu", all_years, default=all_years)
if not sel_years:
    sel_years = all_years

month_range = st.sidebar.slider("Khoảng tháng", 1, 12, (1, 12))
sel_months = list(range(month_range[0], month_range[1] + 1))

all_boroughs = sorted(D["bvm"]["pickup_borough"].unique().tolist())
sel_boroughs = st.sidebar.multiselect("Quận đón (Borough)", all_boroughs, default=all_boroughs)
if not sel_boroughs:
    sel_boroughs = all_boroughs

all_vendors = sorted(D["bvm"]["vendor_name"].unique().tolist())
sel_vendors = st.sidebar.multiselect("Nhà cung cấp (Vendor)", all_vendors, default=all_vendors)
if not sel_vendors:
    sel_vendors = all_vendors

st.sidebar.markdown("---")
st.sidebar.markdown(
    f"""
    **Trạng thái đối soát SQL:** `{REC['reconcile_status']}`  
    **Phạm vi:** `{REC['min_period']}` → `{REC['max_period']}` ({REC['loaded_periods']} tháng)  
    **Tổng chuyến DDS:** `{fmt_int(REC['fact_trips'])}`  
    **Tổng doanh thu:** `${REC['fact_revenue_usd']:,.2f}`  
    **Cập nhật:** `{REC['generated_at']}`
    """
)

# Filtered slices
f_bvm = D["bvm"][
    D["bvm"]["year_num"].isin(sel_years)
    & D["bvm"]["month_num"].isin(sel_months)
    & D["bvm"]["pickup_borough"].isin(sel_boroughs)
    & D["bvm"]["vendor_name"].isin(sel_vendors)
]
f_pay = D["pay"][
    D["pay"]["year_num"].isin(sel_years)
    & D["pay"]["month_num"].isin(sel_months)
    & D["pay"]["pickup_borough"].isin(sel_boroughs)
]
f_monthly = D["monthly"][
    D["monthly"]["year_num"].isin(sel_years) & D["monthly"]["month_num"].isin(sel_months)
]
f_hour = D["hour"][
    D["hour"]["year_num"].isin(sel_years)
    & D["hour"]["month_num"].isin(sel_months)
    & D["hour"]["borough"].isin(sel_boroughs)
]
f_dow = D["dow"][D["dow"]["year_num"].isin(sel_years)]
f_prd = D["prd"][D["prd"]["year_num"].isin(sel_years)]
f_rcm = D["rcm"][
    D["rcm"]["year_num"].isin(sel_years) & D["rcm"]["month_num"].isin(sel_months)
]

# Hero Header
st.markdown(
    f"""
    <div class="hero-banner">
      <div class="hero-title">NYC Yellow Taxi Data Warehouse — Dashboard BI (2024–2025)</div>
      <div class="hero-sub">
        CSC12107 · Nguồn: SQL Server <code>NYCTaxi_DW.dds</code> ({REC['loaded_periods']} tháng: {REC['min_period']} → {REC['max_period']})
        · Shapefile: 263 Taxi Zones (EPSG:2263 → WGS84) · Chính sách ETL: TC27 &amp; TC28 · Đối soát: <b>{REC['reconcile_status']}</b>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "📊 1. Tổng quan (P12)",
        "🗺️ 2. Bản đồ & Tuyến (P13)",
        "📈 3. Phân tích nâng cao (P14)",
        "✅ 4. Chất lượng & Đối soát (DQ)",
    ]
)

# ===========================================================================
# TAB 1: DASHBOARD TONG QUAN (P12 — Co ban #1, #2, #3, #5, #6, #8)
# ===========================================================================
with tab1:
    tot_trips = int(f_bvm["trips"].sum())
    tot_rev = float(f_bvm["revenue_usd"].sum())
    rev_per_trip = safe_div(tot_rev, tot_trips)
    valid_pax = int(f_bvm["valid_passengers"].sum())
    tip_rate_card = safe_div(f_bvm["card_tip_sum"].sum(), f_bvm["card_fare_sum"].sum(), 100.0)
    avg_speed = safe_div(f_bvm["speed_dist_sum"].sum(), f_bvm["speed_dur_min_sum"].sum() / 60.0)

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.markdown(kpi_html("Tổng số chuyến", fmt_trips_short(tot_trips), fmt_int(tot_trips) + " chuyến"), unsafe_allow_html=True)
    c2.markdown(kpi_html("Tổng doanh thu", fmt_usd_short(tot_rev), f"${tot_rev:,.2f}", "gold"), unsafe_allow_html=True)
    c3.markdown(kpi_html("Doanh thu / chuyến", f"${rev_per_trip:,.2f}", "Total Revenue / Trips", "blue"), unsafe_allow_html=True)
    c4.markdown(kpi_html("Hành khách hợp lệ", fmt_trips_short(valid_pax), "G5: 1 ≤ pax ≤ 6", "green"), unsafe_allow_html=True)
    c5.markdown(kpi_html("Tỷ lệ Tip (Card)", f"{tip_rate_card:.2f}%", "Credit card & fare > 0", "green"), unsafe_allow_html=True)
    c6.markdown(kpi_html("Vận tốc TB (mph)", f"{avg_speed:.2f}", "0<dist≤100, dur≥1m, ≤100mph", "purple"), unsafe_allow_html=True)

    st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)

    col_a, col_b = st.columns(2)
    with col_a:
        by_boro = (
            f_bvm.groupby("pickup_borough", as_index=False)[["trips", "revenue_usd"]]
            .sum()
            .sort_values("revenue_usd", ascending=False)
        )
        fig = make_subplots(specs=[[{"secondary_y": True}]])
        fig.add_trace(
            go.Bar(x=by_boro["pickup_borough"], y=by_boro["trips"], name="Số chuyến", marker_color="#1E3A5F"),
            secondary_y=False,
        )
        fig.add_trace(
            go.Scatter(
                x=by_boro["pickup_borough"], y=by_boro["revenue_usd"], name="Doanh thu (USD)",
                mode="lines+markers", line=dict(color="#F5B700", width=3), marker=dict(size=8),
            ),
            secondary_y=True,
        )
        fig.update_layout(
            title="Số chuyến & Doanh thu theo Quận đón (Cơ bản #6)",
            height=380, margin=dict(l=16, r=16, t=44, b=16),
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            template="plotly_white",
        )
        fig.update_yaxes(title_text="Số chuyến", secondary_y=False)
        fig.update_yaxes(title_text="Doanh thu (USD)", secondary_y=True)
        st.plotly_chart(fig, use_container_width=True)

    with col_b:
        by_bv = f_bvm.groupby(["pickup_borough", "vendor_name"], as_index=False)["revenue_usd"].sum()
        fig_bv = px.bar(
            by_bv, x="pickup_borough", y="revenue_usd", color="vendor_name", barmode="group",
            title="Doanh thu theo Quận × Nhà cung cấp (Cơ bản #2)",
            labels={"pickup_borough": "Quận đón", "revenue_usd": "Doanh thu (USD)", "vendor_name": "Vendor"},
            color_discrete_sequence=["#1E3A5F", "#F5B700", "#2563EB", "#10B981", "#94A3B8"],
            template="plotly_white",
        )
        fig_bv.update_layout(height=380, margin=dict(l=16, r=16, t=44, b=16))
        st.plotly_chart(fig_bv, use_container_width=True)

    col_c, col_d = st.columns(2)
    with col_c:
        gran = st.radio("Cấp độ xu hướng thời gian (Cơ bản #1):", ["Tháng", "Ngày"], horizontal=True, key="t1_gran")
        if gran == "Tháng":
            fig_ts = make_subplots(specs=[[{"secondary_y": True}]])
            fig_ts.add_trace(
                go.Bar(x=f_monthly["period_key"], y=f_monthly["trips"], name="Số chuyến", marker_color="#2563EB", opacity=0.85),
                secondary_y=False,
            )
            fig_ts.add_trace(
                go.Scatter(x=f_monthly["period_key"], y=f_monthly["revenue_usd"], name="Doanh thu (USD)", mode="lines+markers", line=dict(color="#F5B700", width=3)),
                secondary_y=True,
            )
            fig_ts.update_layout(
                title="Xu hướng Số chuyến & Doanh thu theo Tháng (toàn bộ 2024–2025)",
                height=360, margin=dict(l=16, r=16, t=44, b=16), template="plotly_white",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            )
        else:
            fd = D["daily"][D["daily"]["year_num"].isin(sel_years) & D["daily"]["month_num"].isin(sel_months)]
            fig_ts = px.line(
                fd, x="full_date", y="trips", title="Xu hướng Số chuyến theo Ngày (Cơ bản #1)",
                labels={"full_date": "Ngày đón", "trips": "Số chuyến"}, template="plotly_white",
                color_discrete_sequence=["#1E3A5F"],
            )
            fig_ts.update_layout(height=360, margin=dict(l=16, r=16, t=44, b=16))
        st.plotly_chart(fig_ts, use_container_width=True)

    with col_d:
        pay_grp = f_pay.copy()
        pay_grp["payment_label"] = pay_grp["payment_code"].astype(str) + " – " + pay_grp["payment_name"]
        by_pay = pay_grp.groupby(["pickup_borough", "payment_label"], as_index=False)["trips"].sum()
        fig_pay = px.bar(
            by_pay, x="pickup_borough", y="trips", color="payment_label",
            title="Cơ cấu Hình thức Thanh toán theo Quận (%) (Cơ bản #3)",
            labels={"pickup_borough": "Quận đón", "trips": "Tỷ trọng (%)", "payment_label": "Thanh toán (mã – tên)"},
            color_discrete_sequence=["#F5B700", "#1E3A5F", "#10B981", "#E66C37", "#DC2626", "#7C3AED", "#94A3B8"],
            template="plotly_white",
        )
        fig_pay.update_layout(height=396, margin=dict(l=16, r=16, t=44, b=16), barnorm="percent", yaxis=dict(title="Tỷ trọng (%)"))
        st.plotly_chart(fig_pay, use_container_width=True)

    col_e, col_f = st.columns([1.05, 1.2])
    with col_e:
        by_hr = f_hour.groupby(["hour_num", "time_band"], as_index=False)[["pickup_trips", "dropoff_trips"]].sum()
        fig_hr = px.bar(
            by_hr, x="hour_num", y="pickup_trips", color="time_band",
            title="Xu hướng Chuyến đón theo Giờ & Khung giờ (0–23h)",
            labels={"hour_num": "Giờ trong ngày", "pickup_trips": "Chuyến đón", "time_band": "Khung giờ"},
            color_discrete_map={"Night": "#0F172A", "Morning": "#F5B700", "Afternoon": "#2563EB", "Evening": "#E66C37"},
            category_orders={"time_band": ["Night", "Morning", "Afternoon", "Evening"]},
            template="plotly_white",
        )
        fig_hr.update_layout(height=360, margin=dict(l=16, r=16, t=44, b=16), xaxis=dict(dtick=1))
        st.plotly_chart(fig_hr, use_container_width=True)

    with col_f:
        prd_agg = (
            f_prd.groupby(["group_order", "passenger_group", "band_order", "distance_band"], as_index=False)[["trips", "revenue_usd"]]
            .sum()
            .sort_values(["group_order", "band_order"])
        )
        piv_prd = prd_agg.pivot_table(
            index=["passenger_group"], columns="distance_band", values="trips", aggfunc="sum", fill_value=0
        )
        band_order = [
            "Under 1 mile", "1 to 3 miles", "3 to 7 miles", "7 to 15 miles", "15 miles and up", "Invalid"
        ]
        piv_prd = piv_prd[[c for c in band_order if c in piv_prd.columns]]
        fig_prd = px.imshow(
            piv_prd, text_auto=",", aspect="auto", color_continuous_scale="Blues",
            title="Nhóm hành khách × Khoảng cự ly (bao gồm Unknown & Invalid) (CB#5)",
            labels={"x": "Khoảng cự ly (TC28)", "y": "Nhóm hành khách (G5)", "color": "Số chuyến"},
        )
        fig_prd.update_layout(height=360, margin=dict(l=16, r=16, t=44, b=16))
        st.plotly_chart(fig_prd, use_container_width=True)

    st.caption(
        "Lưu ý: Bộ lọc Nhà cung cấp (Vendor) chỉ áp dụng cho các KPI và biểu đồ từ bảng borough_vendor_month. "
        "Các bảng toàn kỳ (tháng/ngày, thanh toán, giờ, nhóm khách×cự ly) lọc theo Năm, Tháng và Quận."
    )


# ===========================================================================
# TAB 2: BAN DO & TUYEN (P13 — Co ban #7 & Mo rong #5a)
# ===========================================================================
with tab2:
    st.markdown(
        """
        <div class="section-note">
          <b>Nguồn bản đồ:</b> Shapefile gốc <code>data/source/taxi_zones/taxi_zones.shp</code> (263 polygon, chiếu NAD83 NY StatePlane EPSG:2263 → WGS84 EPSG:4326).
          <b>Chú giải:</b> LocationID <code>-1</code>, <code>264</code> (Unknown), <code>265</code> (Outside of NYC) <b>không có polygon</b> trong shapefile nên được tách riêng khi vẽ bản đồ không gian và xếp hạng tuyến xác định.
        </div>
        """,
        unsafe_allow_html=True,
    )

    mcol1, mcol2, mcol3, mcol4 = st.columns([1.2, 1.0, 1.0, 1.2])
    with mcol1:
        map_mode = st.radio(
            "Vai trò không gian:",
            ["Điểm đón (Pickup)", "Điểm trả (Dropoff)", "Chênh lệch (Pickup - Dropoff)"],
            horizontal=True,
        )
    with mcol2:
        map_metric = st.selectbox("Chỉ số hiển thị:", ["Số chuyến (Trips)", "Doanh thu (USD)"])
    with mcol3:
        top_n = st.slider("Top-N tuyến lộ trình:", 5, 50, 15, step=5)
    with mcol4:
        route_scope = st.selectbox("Phạm vi Top-N tuyến:", ["Toàn bộ (2024–2025)", "Năm 2024", "Năm 2025"])

    # Aggregate zone table for selected years
    z_df = (
        D["zone_yr"][D["zone_yr"]["year_num"].isin(sel_years)]
        .groupby(["location_id", "borough", "zone", "service_zone"], as_index=False)[
            ["pickup_trips", "pickup_revenue", "dropoff_trips", "dropoff_revenue"]
        ]
        .sum()
    )
    z_known = filter_known_zones(z_df, "location_id")
    if map_mode == "Điểm đón (Pickup)":
        metric_col = "pickup_trips" if "Trips" in map_metric else "pickup_revenue"
        rgb_expr = "[255, 195 - properties.metric_ratio * 135, 40 - properties.metric_ratio * 40, 195]"
    elif map_mode == "Điểm trả (Dropoff)":
        metric_col = "dropoff_trips" if "Trips" in map_metric else "dropoff_revenue"
        rgb_expr = "[30, 144 - properties.metric_ratio * 90, 255 - properties.metric_ratio * 40, 195]"
    else:
        z_known["net_trips"] = z_known["pickup_trips"] - z_known["dropoff_trips"]
        z_known["net_revenue"] = z_known["pickup_revenue"] - z_known["dropoff_revenue"]
        metric_col = "net_trips" if "Trips" in map_metric else "net_revenue"
        rgb_expr = "[20 + properties.metric_ratio * 220, 100, 200 - properties.metric_ratio * 140, 195]"

    z_map_df = z_known.copy()
    if map_mode == "Chênh lệch (Pickup - Dropoff)":
        # Normalize abs value for intensity
        z_map_df["_plot_val"] = z_map_df[metric_col].abs()
        gj_colored = build_zone_geojson_with_metrics(D["geojson"], z_map_df, "_plot_val")
    else:
        gj_colored = build_zone_geojson_with_metrics(D["geojson"], z_map_df, metric_col)

    # Select Top-N routes
    if route_scope == "Toàn bộ (2024–2025)":
        r_src = D["routes_known"].head(top_n).copy()
    elif route_scope == "Năm 2024":
        r_src = D["routes_yr"][D["routes_yr"]["year_num"] == 2024].head(top_n).copy()
    else:
        r_src = D["routes_yr"][D["routes_yr"]["year_num"] == 2025].head(top_n).copy()

    r_geo = build_routes_with_coords(r_src, D["centroids"])
    max_rt = float(r_geo["trips"].max()) if len(r_geo) else 1.0
    r_geo["width"] = (r_geo["trips"] / max_rt * 6.0).clip(lower=1.2)
    r_geo["route_label"] = r_geo["pu_zone"] + " → " + r_geo["do_zone"]

    # Map Row
    mc_left, mc_right = st.columns(2)
    with mc_left:
        st.markdown(f"#### Bản đồ Choropleth 263 vùng — {map_mode}")
        view_state = pdk.ViewState(latitude=40.735, longitude=-73.94, zoom=10.1, pitch=0)
        geo_layer = pdk.Layer(
            "GeoJsonLayer",
            gj_colored,
            opacity=0.85,
            stroked=True,
            filled=True,
            get_fill_color=rgb_expr,
            get_line_color=[15, 23, 42, 110],
            line_width_min_pixels=0.6,
            pickable=True,
        )
        tooltip_map = {
            "html": (
                "<b>{zone}</b> (ID: {LocationID})<br/>"
                "Borough: {borough}<br/>"
                "Pickup Trips: {pickup_trips}<br/>"
                "Dropoff Trips: {dropoff_trips}<br/>"
                "Pickup Rev: ${pickup_revenue}<br/>"
                "Dropoff Rev: ${dropoff_revenue}"
            ),
            "style": {"backgroundColor": "#0F172A", "color": "#FFFFFF", "fontSize": "12px"},
        }
        st.pydeck_chart(pdk.Deck(layers=[geo_layer], initial_view_state=view_state, tooltip=tooltip_map, map_style="light"))

    with mc_right:
        st.markdown(f"#### Bản đồ 3D Top-{top_n} Tuyến lộ trình (PU → DO)")
        base_layer = pdk.Layer(
            "GeoJsonLayer",
            D["geojson"],
            filled=True,
            stroked=True,
            get_fill_color=[226, 232, 240, 140],
            get_line_color=[100, 116, 139, 90],
            line_width_min_pixels=0.5,
        )
        arc_layer = pdk.Layer(
            "ArcLayer",
            r_geo,
            get_source_position=["pu_lon", "pu_lat"],
            get_target_position=["do_lon", "do_lat"],
            get_source_color=[245, 183, 0, 220],
            get_target_color=[30, 58, 95, 230],
            get_width="width",
            pickable=True,
            auto_highlight=True,
        )
        view_3d = pdk.ViewState(latitude=40.74, longitude=-73.93, zoom=10.3, pitch=42, bearing=-15)
        tooltip_arc = {
            "html": (
                "<b>#{route_rank}: {pu_zone} → {do_zone}</b><br/>"
                "{pu_borough} → {do_borough}<br/>"
                "Trips: {trips}<br/>"
                "Revenue: ${revenue_usd}"
            ),
            "style": {"backgroundColor": "#0F172A", "color": "#FFFFFF", "fontSize": "12px"},
        }
        st.pydeck_chart(pdk.Deck(layers=[base_layer, arc_layer], initial_view_state=view_3d, tooltip=tooltip_arc, map_style="light"))

    # Top-15 Pickup vs Dropoff Zone Bars + Borough comparison
    zc1, zc2, zc3 = st.columns(3)
    with zc1:
        b_pd = z_df.groupby("borough", as_index=False)[["pickup_trips", "dropoff_trips"]].sum().sort_values("pickup_trips", ascending=False)
        fig_bpd = go.Figure()
        fig_bpd.add_bar(x=b_pd["borough"], y=b_pd["pickup_trips"], name="Pickup", marker_color="#F5B700")
        fig_bpd.add_bar(x=b_pd["borough"], y=b_pd["dropoff_trips"], name="Dropoff", marker_color="#1E3A5F")
        fig_bpd.update_layout(
            barmode="group", title="Pickup vs Dropoff theo Quận (Borough)",
            height=380, margin=dict(l=16, r=16, t=44, b=16), template="plotly_white",
        )
        st.plotly_chart(fig_bpd, use_container_width=True)

    with zc2:
        top_pu = z_known.sort_values("pickup_trips", ascending=False).head(15).sort_values("pickup_trips")
        fig_pu = px.bar(
            top_pu, x="pickup_trips", y="zone", color="borough", orientation="h",
            title="Top-15 Khu vực Đón khách (Pickup Zone)",
            color_discrete_map=BOROUGH_COLORS, template="plotly_white",
            labels={"pickup_trips": "Chuyến đón", "zone": ""},
        )
        fig_pu.update_layout(height=380, margin=dict(l=16, r=16, t=44, b=16), showlegend=False)
        st.plotly_chart(fig_pu, use_container_width=True)

    with zc3:
        top_do = z_known.sort_values("dropoff_trips", ascending=False).head(15).sort_values("dropoff_trips")
        fig_do = px.bar(
            top_do, x="dropoff_trips", y="zone", color="borough", orientation="h",
            title="Top-15 Khu vực Trả khách (Dropoff Zone)",
            color_discrete_map=BOROUGH_COLORS, template="plotly_white",
            labels={"dropoff_trips": "Chuyến trả", "zone": ""},
        )
        fig_do.update_layout(height=380, margin=dict(l=16, r=16, t=44, b=16), showlegend=False)
        st.plotly_chart(fig_do, use_container_width=True)

    st.markdown(f"#### Bảng Top-{top_n} Tuyến lộ trình phổ biến nhất (Cơ bản #7 — {route_scope})")
    show_all_zones_routes = st.checkbox("Hiển thị đối chiếu cả tuyến chứa zone không xác định (-1, 264, 265) [P09 #7a]", value=False)
    if show_all_zones_routes:
        st.dataframe(D["routes_all"], use_container_width=True, hide_index=True)
    else:
        disp = r_src.copy()
        disp["rev_per_trip"] = (disp["revenue_usd"] / disp["trips"]).round(2)
        st.dataframe(disp, use_container_width=True, hide_index=True)


# ===========================================================================
# TAB 3: PHAN TICH NANG CAO (P14 — Mo rong #1, #2, #3, #4, #5b)
# ===========================================================================
with tab3:
    # MR5b: Revenue by Borough x Month Matrix & Hourly Trend
    st.markdown("### 1. Doanh thu theo Quận × Tháng & Xu hướng theo Giờ (Mở rộng #5b)")
    bvm_m = (
        f_bvm.groupby(["pickup_borough", "period_key"], as_index=False)["revenue_usd"]
        .sum()
    )
    piv_bm = bvm_m.pivot_table(index="pickup_borough", columns="period_key", values="revenue_usd", aggfunc="sum", fill_value=0)
    piv_bm = piv_bm.loc[piv_bm.sum(axis=1).sort_values(ascending=False).index]

    fig_bm = px.imshow(
        piv_bm / 1_000_000.0, text_auto=".1f", aspect="auto", color_continuous_scale="YlOrRd",
        title="Ma trận Doanh thu (triệu USD) theo Quận × Tháng (2024-01 → 2025-12)",
        labels={"x": "Kỳ (YYYY-MM)", "y": "Quận đón", "color": "Triệu USD"},
    )
    fig_bm.update_layout(height=360, margin=dict(l=16, r=16, t=44, b=16))
    st.plotly_chart(fig_bm, use_container_width=True)

    hr_agg = f_hour.groupby("hour_num", as_index=False)[["pickup_trips", "dropoff_trips", "pickup_revenue"]].sum()
    fig_hl = go.Figure()
    fig_hl.add_trace(go.Scatter(x=hr_agg["hour_num"], y=hr_agg["pickup_trips"], mode="lines+markers", name="Pickup Trips", line=dict(color="#F5B700", width=3)))
    fig_hl.add_trace(go.Scatter(x=hr_agg["hour_num"], y=hr_agg["dropoff_trips"], mode="lines+markers", name="Dropoff Trips", line=dict(color="#1E3A5F", width=3, dash="dash")))
    fig_hl.update_layout(
        title="Xu hướng Pickup vs Dropoff theo Khung giờ trong ngày (0–23h) (Mở rộng #5b & Cơ bản #4a)",
        xaxis=dict(title="Giờ trong ngày", dtick=1), yaxis=dict(title="Số chuyến"),
        height=340, margin=dict(l=16, r=16, t=44, b=16), template="plotly_white",
    )
    st.plotly_chart(fig_hl, use_container_width=True)

    # MR1: Tip Rate % & Avg Speed by Rate Code
    st.markdown("### 2. So sánh Tỷ lệ Tip % (Card) & Vận tốc trung bình theo Biểu phí (Mở rộng #1)")
    rc_agg = (
        f_rcm.groupby(["rate_code_id", "rate_code_name"], as_index=False)[
            ["trips", "revenue_usd", "card_tip_sum", "card_fare_sum", "card_fare_pos_trips",
             "speed_dist_sum", "speed_dur_min_sum", "speed_valid_trips", "valid_dist_sum", "valid_dist_trips"]
        ]
        .sum()
    )
    rc_agg["tip_rate_card_pct"] = rc_agg.apply(lambda r: safe_div(r["card_tip_sum"], r["card_fare_sum"], 100.0), axis=1)
    rc_agg["avg_speed_mph"] = rc_agg.apply(lambda r: safe_div(r["speed_dist_sum"], r["speed_dur_min_sum"] / 60.0), axis=1)
    rc_agg["avg_dist_mi"] = rc_agg.apply(lambda r: safe_div(r["valid_dist_sum"], r["valid_dist_trips"]), axis=1)
    rc_agg = rc_agg.sort_values("trips", ascending=False)

    col_r1, col_r2 = st.columns([1.25, 1])
    with col_r1:
        fig_rc = make_subplots(specs=[[{"secondary_y": True}]])
        rc_plot = rc_agg[(rc_agg["trips"] > 0) & (rc_agg["rate_code_id"] != 6)]
        fig_rc.add_trace(
            go.Bar(x=rc_plot["rate_code_name"], y=rc_plot["avg_speed_mph"], name="Vận tốc TB (mph)", marker_color="#1E3A5F"),
            secondary_y=False,
        )
        fig_rc.add_trace(
            go.Scatter(
                x=rc_plot["rate_code_name"], y=rc_plot["tip_rate_card_pct"], name="Tip Rate % (Card)",
                mode="lines+markers", line=dict(color="#F5B700", width=3), marker=dict(size=9),
            ),
            secondary_y=True,
        )
        fig_rc.update_layout(
            title="Tip Rate % (Card) & Vận tốc TB theo Biểu phí (ẩn Group ride: 117 chuyến)",
            height=360, margin=dict(l=16, r=16, t=44, b=16), template="plotly_white",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        )
        fig_rc.update_yaxes(title_text="Vận tốc TB (mph)", secondary_y=False)
        fig_rc.update_yaxes(title_text="Tip Rate % (Card)", secondary_y=True)
        st.plotly_chart(fig_rc, use_container_width=True)

    with col_r2:
        st.dataframe(
            rc_agg[["rate_code_id", "rate_code_name", "trips", "tip_rate_card_pct", "avg_speed_mph", "avg_dist_mi"]].round(2),
            use_container_width=True, hide_index=True, height=340,
        )

    # MR2: Apr-Jun Comparison (highlighting May vs June 2024 & 2025)
    st.markdown("### 3. So sánh Doanh thu Tháng 4–6 (đặc biệt Tháng 5 vs Tháng 6) — 2024 vs 2025 (Mở rộng #2)")
    m456 = D["monthly"][D["monthly"]["month_num"].isin([4, 5, 6])].copy()
    m456["month_lbl"] = m456["month_num"].map({4: "Tháng 4 (Apr)", 5: "Tháng 5 (May)", 6: "Tháng 6 (Jun)"})
    c_m1, c_m2 = st.columns([1.2, 1])
    with c_m1:
        fig_m456 = px.bar(
            m456, x="month_lbl", y="revenue_usd", color="year_num", barmode="group",
            text_auto=".3s",
            title="So sánh Doanh thu Tháng 4–6 giữa năm 2024 và 2025",
            labels={"month_lbl": "Tháng", "revenue_usd": "Doanh thu (USD)", "year_num": "Năm"},
            color_discrete_map={2024: "#1E3A5F", 2025: "#F5B700"},
            template="plotly_white",
        )
        fig_m456.update_layout(height=360, margin=dict(l=16, r=16, t=44, b=16))
        st.plotly_chart(fig_m456, use_container_width=True)

    with c_m2:
        rows_56 = []
        for yr in [2024, 2025]:
            r5 = D["monthly"][(D["monthly"]["year_num"] == yr) & (D["monthly"]["month_num"] == 5)]
            r6 = D["monthly"][(D["monthly"]["year_num"] == yr) & (D["monthly"]["month_num"] == 6)]
            if len(r5) and len(r6):
                a, b = r5.iloc[0], r6.iloc[0]
                rows_56.append(
                    {
                        "Năm": yr,
                        "Trips T5": int(a["trips"]),
                        "Trips T6": int(b["trips"]),
                        "Δ Trips %": round((b["trips"] - a["trips"]) / a["trips"] * 100, 2),
                        "Rev T5 ($M)": round(a["revenue_usd"] / 1e6, 2),
                        "Rev T6 ($M)": round(b["revenue_usd"] / 1e6, 2),
                        "Δ Rev ($M)": round((b["revenue_usd"] - a["revenue_usd"]) / 1e6, 2),
                        "Δ Rev %": round((b["revenue_usd"] - a["revenue_usd"]) / a["revenue_usd"] * 100, 2),
                        "Δ Fare ($M)": round((b["sum_fare"] - a["sum_fare"]) / 1e6, 2),
                        "Δ Tip ($M)": round((b["sum_tip"] - a["sum_tip"]) / 1e6, 2),
                        "Δ CBD ($M)": round((b["sum_cbd_congestion_fee"] - a["sum_cbd_congestion_fee"]) / 1e6, 2),
                    }
                )
        st.dataframe(pd.DataFrame(rows_56), use_container_width=True, hide_index=True)
        st.markdown(
            """
            <div class="section-note">
              <b>Nhận xét định lượng:</b> Cả hai năm 2024 và 2025, doanh thu tháng 6 đều <b>giảm</b> so với tháng 5
              chủ yếu do <b>số chuyến giảm</b> (mùa vụ) kèm giảm tương ứng của cước (Fare) và tiền boa (Tip).
              Riêng năm 2025 có thêm khoản phụ phí <code>cbd_congestion_fee</code> (~$0,75/chuyến khu vực CBD) làm mặt bằng doanh thu/chuyến 2025 cao hơn 2024.
            </div>
            """,
            unsafe_allow_html=True,
        )

    # MR3: Revenue per Trip Decomposition
    st.markdown("### 4. Phân rã Doanh thu / Chuyến & Tăng trưởng MoM / YoY (Mở rộng #3 & #4)")
    d1, d2 = st.columns(2)
    with d1:
        m_full = D["monthly"]
        fig_dec = go.Figure()
        for col, name, clr in [
            ("avg_fare", "Fare / chuyến", "#1E3A5F"),
            ("avg_tip", "Tip / chuyến", "#10B981"),
            ("avg_tolls", "Tolls / chuyến", "#7C3AED"),
            ("avg_surcharges", "Surcharges (5 phí) / chuyến", "#F5B700"),
            ("avg_mta_tax", "MTA Tax / chuyến", "#94A3B8"),
        ]:
            fig_dec.add_bar(x=m_full["period_key"], y=m_full[col], name=name, marker_color=clr)
        fig_dec.update_layout(
            barmode="stack", title="Cơ cấu Doanh thu / Chuyến theo Tháng (MR3 — bao gồm CBD fee từ 2025)",
            height=380, margin=dict(l=16, r=16, t=44, b=16), template="plotly_white",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            yaxis_title="USD / chuyến",
        )
        st.plotly_chart(fig_dec, use_container_width=True)

    with d2:
        fig_gr = go.Figure()
        fig_gr.add_trace(go.Scatter(x=m_full["period_key"], y=m_full["trips_mom_pct"], mode="lines+markers", name="Trips MoM %", line=dict(color="#2563EB", width=2)))
        fig_gr.add_trace(go.Scatter(x=m_full["period_key"], y=m_full["revenue_mom_pct"], mode="lines+markers", name="Revenue MoM %", line=dict(color="#F5B700", width=2)))
        fig_gr.add_trace(go.Scatter(x=m_full["period_key"], y=m_full["trips_yoy_pct"], mode="lines+markers", name="Trips YoY %", line=dict(color="#1E3A5F", width=3)))
        fig_gr.add_trace(go.Scatter(x=m_full["period_key"], y=m_full["revenue_yoy_pct"], mode="lines+markers", name="Revenue YoY %", line=dict(color="#10B981", width=3)))
        fig_gr.add_hline(y=0, line_dash="dot", line_color="#64748B")
        fig_gr.update_layout(
            title="Tăng trưởng MoM % & YoY % của Số chuyến & Doanh thu (MR4)",
            height=380, margin=dict(l=16, r=16, t=44, b=16), template="plotly_white",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
            yaxis_title="%",
        )
        st.plotly_chart(fig_gr, use_container_width=True)


# ===========================================================================
# TAB 4: CHAT LUONG & DOI SOAT (DQ)
# ===========================================================================
with tab4:
    q1, q2, q3, q4, q5 = st.columns(5)
    q1.markdown(kpi_html("Đối soát DDS vs STG", REC["reconcile_status"], f"{fmt_int(REC['fact_trips'])} dòng", "green"), unsafe_allow_html=True)
    q2.markdown(kpi_html("Dòng Reject (STG)", fmt_trips_short(REC["rejected_rows"]), f"{REC['rejected_rows']/REC['source_rows_total']*100:.2f}% tổng nguồn", "red"), unsafe_allow_html=True)
    q3.markdown(kpi_html("Unknown Pax (G5)", fmt_trips_short(REC["unknown_pax_trips"]), f"{REC['unknown_pax_trips']/REC['fact_trips']*100:.2f}% DDS", "gold"), unsafe_allow_html=True)
    q4.markdown(kpi_html("Invalid Distance (TC28)", fmt_trips_short(REC["invalid_dist_trips"]), f"{REC['invalid_dist_trips']/REC['fact_trips']*100:.2f}% DDS", "gold"), unsafe_allow_html=True)
    q5.markdown(kpi_html("Tổng CBD Fee (2025)", fmt_usd_short(D["monthly"]["sum_cbd_congestion_fee"].sum()), "2024 = $0.00 (TC23)", "blue"), unsafe_allow_html=True)

    st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
    st.markdown("#### Bảng đối soát & chất lượng theo từng kỳ (24 tháng: 2024-01 → 2025-12)")
    dq_cols = [
        "period_key", "trips", "revenue_usd", "revenue_per_trip", "valid_passengers",
        "unknown_pax_pct", "invalid_dist_pct", "dist_le_zero_trips", "dist_gt_100_trips",
        "fare_le_zero_trips", "duration_lt_1m_trips", "sum_cbd_congestion_fee",
        "trips_mom_pct", "trips_yoy_pct", "revenue_mom_pct", "revenue_yoy_pct",
    ]
    st.dataframe(D["monthly"][dq_cols].round(2), use_container_width=True, hide_index=True)

    st.markdown(
        """
        <div class="section-note">
          <b>Từ điển KPI thống nhất (P08 / P09 / P10 / P11):</b><br/>
          • <b>Total Trips:</b> <code>SUM(trip_count)</code> | <b>Total Revenue:</b> <code>SUM(total_amount)</code> | <b>Revenue/Trip:</b> <code>Total Revenue / Total Trips</code>.<br/>
          • <b>Valid Passengers (G5):</b> Chỉ cộng <code>passenger_count BETWEEN 1 AND 6</code>; NULL/0/&gt;6 (chủ yếu Flex Fare <code>payment_code=0</code>) tách thành nhóm <code>Unknown</code>.<br/>
          • <b>Tip Rate % (Card):</b> Tính riêng <code>payment_code = 1</code> (Credit Card) và <code>fare_amount &gt; 0</code>.<br/>
          • <b>Avg Speed (mph):</b> Chỉ tính khi <code>0 &lt; distance ≤ 100</code>, <code>duration ≥ 1 phút</code>, <code>tốc độ ≤ 100 mph</code>.<br/>
          • <b>TC27 (Dedup):</b> Loại trùng hoàn toàn 20 cột nghiệp vụ (<code>DUPLICATE_ROW</code> vào <code>stg.yellow_trip_reject</code>).<br/>
          • <b>TC28 (Invalid Distance):</b> Giữ chuyến <code>distance ≤ 0 / NULL / &gt; 100</code> ở Staging và ánh xạ vào <code>dim_distance_band = 'Invalid'</code>.
        </div>
        """,
        unsafe_allow_html=True,
    )
