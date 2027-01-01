"""Build a complete 4-page PBIR v2.0.0 Power BI Report definition inside a copy
of NYC_Taxi_Dashboard.pbix (preserving DataModel intact).

Usage:
    python dashboard/build_pbir_report.py --input NYC_Taxi_Dashboard.pbix --output NYC_Taxi_Dashboard_Full.pbix

Note: Do NOT overwrite the .pbix file while Power BI Desktop has it locked open!
Close Power BI Desktop (after pressing Ctrl+S to persist TOM model edits), then run with
--output NYC_Taxi_Dashboard.pbix or open the generated file directly to inspect & save.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
THEME_SRC = Path(__file__).resolve().parent / "nyc_taxi_theme.json"
THEME_REL = "CustomThemes/NYC_Taxi_DW.json"

SCHEMA_REPORT = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/3.4.0/schema.json"
SCHEMA_PAGES = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json"
SCHEMA_PAGE = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json"
SCHEMA_VISUAL = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.15.0/schema.json"


def vid(seed: str) -> str:
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:20]


def lit(val: str) -> dict[str, Any]:
    return {"expr": {"Literal": {"Value": val}}}


def solid_color(hex_color: str) -> dict[str, Any]:
    return {"solid": {"color": lit(f"'{hex_color}'")}}


def col_field(table: str, prop: str, active: bool = True) -> dict[str, Any]:
    d: dict[str, Any] = {
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": table}},
                "Property": prop,
            }
        },
        "queryRef": f"{table}.{prop}",
        "nativeQueryRef": prop,
    }
    if active:
        d["active"] = True
    return d


def meas_field(table: str, prop: str) -> dict[str, Any]:
    return {
        "field": {
            "Measure": {
                "Expression": {"SourceRef": {"Entity": table}},
                "Property": prop,
            }
        },
        "queryRef": f"{table}.{prop}",
        "nativeQueryRef": prop,
    }


def make_title_obj(text: str, font_size: int = 12, color: str = "#0F172A", show: bool = True) -> list[dict[str, Any]]:
    return [
        {
            "properties": {
                "show": lit("true" if show else "false"),
                "text": lit(f"'{text}'"),
                "fontSize": lit(f"{font_size}D"),
                "fontColor": solid_color(color),
                "fontFamily": lit("'Segoe UI Semibold'"),
            }
        }
    ]


def make_bg_obj(color: str = "#FFFFFF", show: bool = True, transparency: int = 0) -> list[dict[str, Any]]:
    return [
        {
            "properties": {
                "show": lit("true" if show else "false"),
                "color": solid_color(color),
                "transparency": lit(f"{transparency}D"),
            }
        }
    ]


def make_border_obj(color: str = "#E2E8F0", show: bool = True, radius: int = 8) -> list[dict[str, Any]]:
    return [
        {
            "properties": {
                "show": lit("true" if show else "false"),
                "color": solid_color(color),
                "radius": lit(f"{radius}D"),
            }
        }
    ]


def header_banner(page_id: str, title: str, subtitle: str) -> dict[str, Any]:
    return {
        "$schema": SCHEMA_VISUAL,
        "name": vid(f"{page_id}_header"),
        "position": {"x": 0, "y": 0, "z": 100, "height": 72, "width": 1920, "tabOrder": 0},
        "visual": {
            "visualType": "textbox",
            "objects": {
                "general": [
                    {
                        "properties": {
                            "paragraphs": [
                                {
                                    "textRuns": [
                                        {
                                            "value": f"   {title}",
                                            "textStyle": {
                                                "fontFamily": "Segoe UI Bold",
                                                "fontSize": "18pt",
                                                "color": "#F5B700",
                                            },
                                        }
                                    ]
                                },
                                {
                                    "textRuns": [
                                        {
                                            "value": f"   {subtitle}",
                                            "textStyle": {
                                                "fontFamily": "Segoe UI",
                                                "fontSize": "9.5pt",
                                                "color": "#CBD5E1",
                                            },
                                        }
                                    ]
                                },
                            ]
                        }
                    }
                ]
            },
            "visualContainerObjects": {
                "background": make_bg_obj("#0F172A", True, 0),
                "border": make_border_obj("#F5B700", False, 0),
                "title": make_title_obj("", show=False),
            },
            "drillFilterOtherVisuals": True,
        },
    }


def info_textbox(name: str, x: int, y: int, w: int, h: int, heading: str, body_lines: list[str]) -> dict[str, Any]:
    paras: list[dict[str, Any]] = [
        {
            "textRuns": [
                {
                    "value": heading,
                    "textStyle": {
                        "fontFamily": "Segoe UI Semibold",
                        "fontSize": "11.5pt",
                        "color": "#1E3A5F",
                    },
                }
            ]
        }
    ]
    for line in body_lines:
        paras.append(
            {
                "textRuns": [
                    {
                        "value": line,
                        "textStyle": {
                            "fontFamily": "Segoe UI",
                            "fontSize": "9.5pt",
                            "color": "#334155",
                        },
                    }
                ]
            }
        )
    return {
        "$schema": SCHEMA_VISUAL,
        "name": vid(name),
        "position": {"x": x, "y": y, "z": 50, "height": h, "width": w},
        "visual": {
            "visualType": "textbox",
            "objects": {"general": [{"properties": {"paragraphs": paras}}]},
            "visualContainerObjects": {
                "background": make_bg_obj("#FFFFFF", True, 0),
                "border": make_border_obj("#CBD5E1", True, 8),
                "title": make_title_obj("", show=False),
            },
            "drillFilterOtherVisuals": True,
        },
    }


def slicer_visual(name: str, x: int, y: int, w: int, h: int, label: str, table: str, prop: str) -> dict[str, Any]:
    return {
        "$schema": SCHEMA_VISUAL,
        "name": vid(name),
        "position": {"x": x, "y": y, "z": 20, "height": h, "width": w},
        "visual": {
            "visualType": "slicer",
            "query": {
                "queryState": {
                    "Values": {"projections": [col_field(table, prop, active=True)]}
                }
            },
            "objects": {
                "data": [{"properties": {"mode": lit("'Dropdown'")}}],
                "header": [
                    {
                        "properties": {
                            "show": lit("true"),
                            "text": lit(f"'{label}'"),
                            "fontSize": lit("10D"),
                            "fontColor": solid_color("#1E3A5F"),
                        }
                    }
                ],
            },
            "visualContainerObjects": {
                "background": make_bg_obj("#FFFFFF", True, 0),
                "border": make_border_obj("#CBD5E1", True, 8),
                "title": make_title_obj("", show=False),
            },
            "drillFilterOtherVisuals": True,
        },
    }


def kpi_card(name: str, x: int, y: int, w: int, h: int, title: str, measure_name: str, accent: str = "#1E3A5F") -> dict[str, Any]:
    return {
        "$schema": SCHEMA_VISUAL,
        "name": vid(name),
        "position": {"x": x, "y": y, "z": 10, "height": h, "width": w},
        "visual": {
            "visualType": "card",
            "query": {
                "queryState": {
                    "Values": {"projections": [meas_field("dds fact_trip", measure_name)]}
                }
            },
            "objects": {
                "labels": [
                    {
                        "properties": {
                            "fontSize": lit("22D"),
                            "color": solid_color(accent),
                        }
                    }
                ],
                "categoryLabels": [{"properties": {"show": lit("false")}}],
            },
            "visualContainerObjects": {
                "title": make_title_obj(title, font_size=10, color="#64748B", show=True),
                "background": make_bg_obj("#FFFFFF", True, 0),
                "border": make_border_obj("#E2E8F0", True, 8),
            },
            "drillFilterOtherVisuals": True,
        },
    }


def chart_visual(
    name: str,
    visual_type: str,
    x: int,
    y: int,
    w: int,
    h: int,
    title: str,
    query_state: dict[str, Any],
    sort_field: dict[str, Any] | None = None,
    sort_dir: str = "Descending",
    filters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    query: dict[str, Any] = {"queryState": query_state}
    if sort_field is not None:
        query["sortDefinition"] = {
            "sort": [{"field": sort_field, "direction": sort_dir}],
            "isDefaultSort": False,
        }
    v: dict[str, Any] = {
        "$schema": SCHEMA_VISUAL,
        "name": vid(name),
        "position": {"x": x, "y": y, "z": 5, "height": h, "width": w},
        "visual": {
            "visualType": visual_type,
            "query": query,
            "visualContainerObjects": {
                "title": make_title_obj(title, font_size=11.5, color="#0F172A", show=True),
                "background": make_bg_obj("#FFFFFF", True, 0),
                "border": make_border_obj("#E2E8F0", True, 8),
            },
            "drillFilterOtherVisuals": True,
        },
    }
    if filters:
        v["filterConfig"] = {"filters": filters}
    return v


def exclude_unknown_loc_filter(seed: str) -> dict[str, Any]:
    return {
        "name": vid(seed),
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": "dds dim_location"}},
                "Property": "location_id",
            }
        },
        "type": "Categorical",
        "filter": {
            "Version": 2,
            "From": [{"Name": "l", "Entity": "dds dim_location", "Type": 0}],
            "Where": [
                {
                    "Condition": {
                        "Not": {
                            "Expression": {
                                "In": {
                                    "Expressions": [
                                        {
                                            "Column": {
                                                "Expression": {"SourceRef": {"Source": "l"}},
                                                "Property": "location_id",
                                            }
                                        }
                                    ],
                                    "Values": [
                                        [{"Literal": {"Value": "-1L"}}],
                                        [{"Literal": {"Value": "264L"}}],
                                        [{"Literal": {"Value": "265L"}}],
                                    ],
                                }
                            }
                        }
                    }
                }
            ],
        },
    }


def build_pages() -> list[tuple[dict[str, Any], list[dict[str, Any]]]]:
    pages: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

    # =========================================================================
    # PAGE 1: TONG QUAN (P12 - Co ban #1, #2, #3, #5, #6, #8)
    # =========================================================================
    p1_id = vid("page_overview_p12")
    p1_meta = {
        "$schema": SCHEMA_PAGE,
        "name": p1_id,
        "displayName": "1. Tổng quan (P12)",
        "displayOption": "FitToPage",
        "height": 1080,
        "width": 1920,
    }
    p1_vis = [
        header_banner(
            p1_id,
            "NYC YELLOW TAXI DW — DASHBOARD TỔNG QUAN (2024–2025)",
            "Cơ bản #1, #2, #3, #5, #6, #8 | Nguồn: NYCTaxi_DW.dds (24 tháng, 85,74M chuyến, $2,47B — đã đối soát SQL/SSAS)",
        ),
        # Slicers
        slicer_visual("p1_s1", 20, 84, 455, 76, "Năm (Year)", "dds dim_date", "year_num"),
        slicer_visual("p1_s2", 495, 84, 455, 76, "Tháng (Month)", "dds dim_date", "month_num"),
        slicer_visual("p1_s3", 970, 84, 455, 76, "Quận đón (Pickup Borough)", "dds dim_location", "borough"),
        slicer_visual("p1_s4", 1445, 84, 455, 76, "Nhà cung cấp (Vendor)", "dds dim_vendor", "vendor_name"),
        # 6 KPI Cards
        kpi_card("p1_k1", 20, 174, 300, 108, "TỔNG SỐ CHUYẾN", "Total Trips", "#1E3A5F"),
        kpi_card("p1_k2", 336, 174, 300, 108, "TỔNG DOANH THU (USD)", "Total Revenue", "#B45309"),
        kpi_card("p1_k3", 652, 174, 300, 108, "DOANH THU / CHUYẾN", "Revenue per Trip", "#1E3A5F"),
        kpi_card("p1_k4", 968, 174, 300, 108, "HÀNH KHÁCH HỢP LỆ (G5)", "Valid Passengers", "#0F766E"),
        kpi_card("p1_k5", 1284, 174, 300, 108, "TỶ LỆ TIP % (CREDIT CARD)", "Tip Rate % (Card)", "#15803D"),
        kpi_card("p1_k6", 1600, 174, 300, 108, "VẬN TỐC TB (MPH)", "Avg Speed (mph)", "#2563EB"),
        # Row 2 Charts
        chart_visual(
            "p1_c1",
            "lineClusteredColumnComboChart",
            20,
            298,
            615,
            370,
            "Số chuyến & Doanh thu theo Quận đón (CB#6)",
            {
                "Category": {"projections": [col_field("dds dim_location", "borough")]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Trips")]},
                "Y2": {"projections": [meas_field("dds fact_trip", "Total Revenue")]},
            },
            sort_field=meas_field("dds fact_trip", "Total Revenue")["field"],
            sort_dir="Descending",
        ),
        chart_visual(
            "p1_c2",
            "lineChart",
            652,
            298,
            616,
            370,
            "Xu hướng Số chuyến theo Tháng (2024–2025) (CB#1)",
            {
                "Category": {"projections": [col_field("dds dim_date", "year_month")]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Trips")]},
            },
            sort_field=col_field("dds dim_date", "year_month")["field"],
            sort_dir="Ascending",
        ),
        chart_visual(
            "p1_c3",
            "clusteredColumnChart",
            1285,
            298,
            615,
            370,
            "Doanh thu theo Quận × Nhà cung cấp (CB#2)",
            {
                "Category": {"projections": [col_field("dds dim_location", "borough")]},
                "Series": {"projections": [col_field("dds dim_vendor", "vendor_name", active=False)]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Revenue")]},
            },
            sort_field=meas_field("dds fact_trip", "Total Revenue")["field"],
            sort_dir="Descending",
        ),
        # Row 3 Charts
        chart_visual(
            "p1_c4",
            "hundredPercentStackedBarChart",
            20,
            684,
            615,
            376,
            "Cơ cấu Hình thức Thanh toán theo Quận (CB#3)",
            {
                "Category": {"projections": [col_field("dds dim_location", "borough")]},
                "Series": {"projections": [col_field("dds dim_payment_type", "payment_name", active=False)]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Trips")]},
            },
        ),
        chart_visual(
            "p1_c5",
            "clusteredColumnChart",
            652,
            684,
            616,
            376,
            "Xu hướng Chuyến đón theo Giờ (0–23h) (CB#4)",
            {
                "Category": {"projections": [col_field("dds dim_time", "hour_num")]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Trips")]},
            },
            sort_field=col_field("dds dim_time", "hour_num")["field"],
            sort_dir="Ascending",
        ),
        chart_visual(
            "p1_c6",
            "pivotTable",
            1285,
            684,
            615,
            376,
            "Nhóm khách × Cự ly × Biểu phí (CB#5)",
            {
                "Rows": {
                    "projections": [
                        col_field("dds dim_passenger_group", "group_name"),
                        col_field("dds dim_distance_band", "band_name", active=False),
                    ]
                },
                "Columns": {"projections": [col_field("dds dim_rate_code", "rate_code_name")]},
                "Values": {
                    "projections": [
                        meas_field("dds fact_trip", "Total Trips"),
                    ]
                },
            },
        ),
    ]
    pages.append((p1_meta, p1_vis))

    # =========================================================================
    # PAGE 2: BAN DO & TUYEN (P13 - Co ban #7 & Mo rong #5a)
    # =========================================================================
    p2_id = vid("page_map_routes_p13")
    p2_meta = {
        "$schema": SCHEMA_PAGE,
        "name": p2_id,
        "displayName": "2. Bản đồ & Tuyến (P13)",
        "displayOption": "FitToPage",
        "height": 1080,
        "width": 1920,
    }
    p2_vis = [
        header_banner(
            p2_id,
            "NYC YELLOW TAXI DW — KHU VỰC ĐÓN/TRẢ & TUYẾN LỘ TRÌNH (PU → DO)",
            "Cơ bản #7 & Mở rộng #5a | Active: Pickup (pu_location_key) | Dropoff: USERELATIONSHIP(do_location_key) | Đã loại trừ zone -1, 264, 265 trên Top Zone",
        ),
        slicer_visual("p2_s1", 20, 84, 455, 76, "Năm (Year)", "dds dim_date", "year_num"),
        slicer_visual("p2_s2", 495, 84, 455, 76, "Tháng (Month)", "dds dim_date", "month_num"),
        slicer_visual("p2_s3", 970, 84, 455, 76, "Quận (Borough)", "dds dim_location", "borough"),
        slicer_visual("p2_s4", 1445, 84, 455, 76, "Service Zone", "dds dim_location", "service_zone"),
        kpi_card("p2_k1", 20, 174, 360, 104, "CHUYẾN ĐÓN (PICKUP)", "Total Trips", "#1E3A5F"),
        kpi_card("p2_k2", 396, 174, 360, 104, "CHUYẾN TRẢ (DROPOFF)", "Dropoff Location Trips", "#2563EB"),
        kpi_card("p2_k3", 772, 174, 360, 104, "CHUYẾN XÁC ĐỊNH ZONE", "Known Zone Trips", "#0F766E"),
        kpi_card("p2_k4", 1148, 174, 360, 104, "DOANH THU PICKUP", "Total Revenue", "#B45309"),
        kpi_card("p2_k5", 1524, 174, 376, 104, "CỰ LY TB HỢP LỆ (MI)", "Avg Distance (Valid mi)", "#7C3AED"),
        # Row 2
        chart_visual(
            "p2_c1",
            "clusteredColumnChart",
            20,
            294,
            615,
            390,
            "So sánh Pickup vs Dropoff theo Quận (Borough)",
            {
                "Category": {"projections": [col_field("dds dim_location", "borough")]},
                "Y": {
                    "projections": [
                        meas_field("dds fact_trip", "Total Trips"),
                        meas_field("dds fact_trip", "Dropoff Location Trips"),
                    ]
                },
            },
            sort_field=meas_field("dds fact_trip", "Total Trips")["field"],
            sort_dir="Descending",
        ),
        chart_visual(
            "p2_c2",
            "clusteredBarChart",
            652,
            294,
            616,
            390,
            "Top Khu vực Đón khách (Pickup Zone — loại -1/264/265)",
            {
                "Category": {"projections": [col_field("dds dim_location", "zone")]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Trips")]},
            },
            sort_field=meas_field("dds fact_trip", "Total Trips")["field"],
            sort_dir="Descending",
            filters=[exclude_unknown_loc_filter("p2_c2_flt")],
        ),
        chart_visual(
            "p2_c3",
            "clusteredBarChart",
            1285,
            294,
            615,
            390,
            "Top Khu vực Trả khách (Dropoff Zone — loại -1/264/265)",
            {
                "Category": {"projections": [col_field("dds dim_location", "zone")]},
                "Y": {"projections": [meas_field("dds fact_trip", "Dropoff Location Trips")]},
            },
            sort_field=meas_field("dds fact_trip", "Dropoff Location Trips")["field"],
            sort_dir="Descending",
            filters=[exclude_unknown_loc_filter("p2_c3_flt")],
        ),
        # Row 3
        chart_visual(
            "p2_t1",
            "tableEx",
            20,
            700,
            1100,
            360,
            "Chi tiết Khu vực NYC Taxi Zones (LocationID, Borough, Zone, Pickup, Dropoff, Revenue)",
            {
                "Values": {
                    "projections": [
                        col_field("dds dim_location", "location_id"),
                        col_field("dds dim_location", "borough", active=False),
                        col_field("dds dim_location", "zone", active=False),
                        col_field("dds dim_location", "service_zone", active=False),
                        meas_field("dds fact_trip", "Total Trips"),
                        meas_field("dds fact_trip", "Dropoff Location Trips"),
                        meas_field("dds fact_trip", "Total Revenue"),
                        meas_field("dds fact_trip", "Revenue per Trip"),
                    ]
                }
            },
            sort_field=meas_field("dds fact_trip", "Total Trips")["field"],
            sort_dir="Descending",
        ),
        chart_visual(
            "p2_m1",
            "pivotTable",
            1138,
            700,
            450,
            360,
            "Pickup theo Quận × Khung giờ",
            {
                "Rows": {"projections": [col_field("dds dim_location", "borough")]},
                "Columns": {"projections": [col_field("dds dim_time", "time_band")]},
                "Values": {"projections": [meas_field("dds fact_trip", "Total Trips")]},
            },
        ),
        info_textbox(
            "p2_note",
            1604,
            700,
            296,
            360,
            "Hướng dẫn Bản đồ Polygon & Top-N Tuyến",
            [
                "• Shapefile 263 vùng NYC đã chuyển sang:",
                "  dashboard/data/nyc_taxi_zones.topojson",
                "  (dùng cho Power BI Shape Map visual).",
                "",
                "• Bật Shape Map: File > Options > Preview",
                "  features > Shape map visual.",
                "",
                "• Bản đồ Choropleth 263 vùng + 3D Arc",
                "  Top-N tuyến (PU→DO) đầy đủ có tại:",
                "  streamlit run dashboard/app.py",
                "",
                "• Lưu ý: LocationID 264/265 là Unknown",
                "  / Outside of NYC (không có polygon).",
            ],
        ),
    ]
    pages.append((p2_meta, p2_vis))

    # =========================================================================
    # PAGE 3: PHAN TICH NANG CAO (P14 - Mo rong #1, #2, #3, #4, #5b)
    # =========================================================================
    p3_id = vid("page_advanced_p14")
    p3_meta = {
        "$schema": SCHEMA_PAGE,
        "name": p3_id,
        "displayName": "3. Phân tích nâng cao (P14)",
        "displayOption": "FitToPage",
        "height": 1080,
        "width": 1920,
    }
    p3_vis = [
        header_banner(
            p3_id,
            "NYC YELLOW TAXI DW — PHÂN TÍCH NÂNG CAO (MR1–MR4 & MR5b)",
            "Tip% & Vận tốc theo biểu phí | So sánh Apr–Jun 2024 vs 2025 | Phân rã doanh thu/chuyến | MoM & YoY | Doanh thu Quận × Tháng & Xu hướng giờ",
        ),
        slicer_visual("p3_s1", 20, 84, 455, 76, "Năm (Year)", "dds dim_date", "year_num"),
        slicer_visual("p3_s2", 495, 84, 455, 76, "Tháng (Month)", "dds dim_date", "month_num"),
        slicer_visual("p3_s3", 970, 84, 455, 76, "Quận đón (Borough)", "dds dim_location", "borough"),
        slicer_visual("p3_s4", 1445, 84, 455, 76, "Loại biểu phí (Rate Code)", "dds dim_rate_code", "rate_code_name"),
        # KPI Cards (select a month in slicer for MoM/YoY)
        kpi_card("p3_k1", 20, 174, 300, 104, "TRIPS MoM %", "Trips MoM %", "#1E3A5F"),
        kpi_card("p3_k2", 336, 174, 300, 104, "TRIPS YoY %", "Trips YoY %", "#2563EB"),
        kpi_card("p3_k3", 652, 174, 300, 104, "REVENUE MoM %", "Revenue MoM %", "#B45309"),
        kpi_card("p3_k4", 968, 174, 300, 104, "REVENUE YoY %", "Revenue YoY %", "#0F766E"),
        kpi_card("p3_k5", 1284, 174, 300, 104, "TIP RATE % (CARD)", "Tip Rate % (Card)", "#15803D"),
        kpi_card("p3_k6", 1600, 174, 300, 104, "VẬN TỐC TB (MPH)", "Avg Speed (mph)", "#7C3AED"),
        # Row 2
        chart_visual(
            "p3_c1",
            "pivotTable",
            20,
            294,
            660,
            372,
            "Doanh thu theo Quận × Tháng (Mở rộng #5b)",
            {
                "Rows": {"projections": [col_field("dds dim_location", "borough")]},
                "Columns": {
                    "projections": [
                        col_field("dds dim_date", "year_num"),
                        col_field("dds dim_date", "month_num", active=False),
                    ]
                },
                "Values": {"projections": [meas_field("dds fact_trip", "Total Revenue")]},
            },
        ),
        chart_visual(
            "p3_c2",
            "lineChart",
            696,
            294,
            588,
            372,
            "Xu hướng theo Giờ: Pickup vs Dropoff (MR5b & CB4)",
            {
                "Category": {"projections": [col_field("dds dim_time", "hour_num")]},
                "Y": {
                    "projections": [
                        meas_field("dds fact_trip", "Total Trips"),
                        meas_field("dds fact_trip", "Dropoff Time Trips"),
                    ]
                },
            },
            sort_field=col_field("dds dim_time", "hour_num")["field"],
            sort_dir="Ascending",
        ),
        chart_visual(
            "p3_c3",
            "lineClusteredColumnComboChart",
            1300,
            294,
            600,
            372,
            "Tip Rate % (Card) & Vận tốc theo Biểu phí (MR1)",
            {
                "Category": {"projections": [col_field("dds dim_rate_code", "rate_code_name")]},
                "Y": {"projections": [meas_field("dds fact_trip", "Avg Speed (mph)")]},
                "Y2": {"projections": [meas_field("dds fact_trip", "Tip Rate % (Card)")]},
            },
            sort_field=meas_field("dds fact_trip", "Avg Speed (mph)")["field"],
            sort_dir="Descending",
        ),
        # Row 3
        chart_visual(
            "p3_c4",
            "clusteredColumnChart",
            20,
            682,
            615,
            378,
            "So sánh Doanh thu theo Tháng: 2024 vs 2025 (MR2 & MR4)",
            {
                "Category": {"projections": [col_field("dds dim_date", "month_num")]},
                "Series": {"projections": [col_field("dds dim_date", "year_num", active=False)]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Revenue")]},
            },
            sort_field=col_field("dds dim_date", "month_num")["field"],
            sort_dir="Ascending",
        ),
        chart_visual(
            "p3_c5",
            "stackedColumnChart",
            652,
            682,
            616,
            378,
            "Phân rã Doanh thu / Chuyến theo Tháng (MR3)",
            {
                "Category": {"projections": [col_field("dds dim_date", "year_month")]},
                "Y": {
                    "projections": [
                        meas_field("dds fact_trip", "Fare per Trip"),
                        meas_field("dds fact_trip", "Tip per Trip"),
                        meas_field("dds fact_trip", "Tolls per Trip"),
                        meas_field("dds fact_trip", "Surcharges per Trip"),
                    ]
                },
            },
            sort_field=col_field("dds dim_date", "year_month")["field"],
            sort_dir="Ascending",
        ),
        chart_visual(
            "p3_c6",
            "lineChart",
            1285,
            682,
            615,
            378,
            "Tăng trưởng MoM % & YoY % theo Tháng (MR4)",
            {
                "Category": {"projections": [col_field("dds dim_date", "year_month")]},
                "Y": {
                    "projections": [
                        meas_field("dds fact_trip", "Trips YoY %"),
                        meas_field("dds fact_trip", "Revenue YoY %"),
                        meas_field("dds fact_trip", "Revenue MoM %"),
                    ]
                },
            },
            sort_field=col_field("dds dim_date", "year_month")["field"],
            sort_dir="Ascending",
        ),
    ]
    pages.append((p3_meta, p3_vis))

    # =========================================================================
    # PAGE 4: CHAT LUONG & PHAM VI (DQ - P07/P16/TC27/TC28)
    # =========================================================================
    p4_id = vid("page_dq_coverage")
    p4_meta = {
        "$schema": SCHEMA_PAGE,
        "name": p4_id,
        "displayName": "4. Chất lượng & Phạm vi (DQ)",
        "displayOption": "FitToPage",
        "height": 1080,
        "width": 1920,
    }
    p4_vis = [
        header_banner(
            p4_id,
            "KIỂM SOÁT CHẤT LƯỢNG DỮ LIỆU & PHẠM VI 24 THÁNG (TC27 / TC28 / G5)",
            "Đối soát KPI đồng nhất với SQL P09/P10 và SSAS P11 | Lưu ý tỷ lệ Unknown (Flex Fare) và Invalid Distance (TC28)",
        ),
        kpi_card("p4_k1", 20, 92, 300, 108, "TỔNG CHUYẾN DDS", "Total Trips", "#1E3A5F"),
        kpi_card("p4_k2", 336, 92, 300, 108, "TỔNG DOANH THU DDS", "Total Revenue", "#B45309"),
        kpi_card("p4_k3", 652, 92, 300, 108, "UNKNOWN PASSENGER TRIPS", "Unknown Passenger Trips", "#DC2626"),
        kpi_card("p4_k4", 968, 92, 300, 108, "UNKNOWN PASSENGER %", "Unknown Passenger %", "#DC2626"),
        kpi_card("p4_k5", 1284, 92, 300, 108, "INVALID DISTANCE (TC28)", "Invalid Distance Trips", "#D97706"),
        kpi_card("p4_k6", 1600, 92, 300, 108, "INVALID DISTANCE %", "Invalid Distance %", "#D97706"),
        chart_visual(
            "p4_t1",
            "tableEx",
            20,
            218,
            1180,
            490,
            "Coverage & KPI từng kỳ (2024-01 → 2025-12)",
            {
                "Values": {
                    "projections": [
                        col_field("dds fact_trip", "period_key"),
                        meas_field("dds fact_trip", "Total Trips"),
                        meas_field("dds fact_trip", "Total Revenue"),
                        meas_field("dds fact_trip", "Revenue per Trip"),
                        meas_field("dds fact_trip", "Valid Passengers"),
                        meas_field("dds fact_trip", "Unknown Passenger %"),
                        meas_field("dds fact_trip", "Invalid Distance %"),
                        meas_field("dds fact_trip", "CBD Congestion Fee"),
                    ]
                }
            },
            sort_field=col_field("dds fact_trip", "period_key")["field"],
            sort_dir="Ascending",
        ),
        chart_visual(
            "p4_c1",
            "clusteredBarChart",
            1218,
            218,
            682,
            238,
            "Phân bố Khoảng cự ly (bao gồm Invalid theo TC28)",
            {
                "Category": {"projections": [col_field("dds dim_distance_band", "band_name")]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Trips")]},
            },
        ),
        chart_visual(
            "p4_c2",
            "clusteredBarChart",
            1218,
            470,
            682,
            238,
            "Phân bố Nhóm hành khách (bao gồm Unknown theo G5)",
            {
                "Category": {"projections": [col_field("dds dim_passenger_group", "group_name")]},
                "Y": {"projections": [meas_field("dds fact_trip", "Total Trips")]},
            },
        ),
        info_textbox(
            "p4_dict",
            20,
            726,
            1880,
            332,
            "ĐỊNH NGHĨA KPI THỐNG NHẤT (P08 / P09 / P10 / P11) & CHÚ THÍCH KIỂM TOÁN",
            [
                "• Phạm vi nạp thực tế (NYCTaxi_DW): 24 tháng đầy đủ từ 2024-01 đến 2025-12 (85.743.992 chuyến hợp lệ | 4.148.330 reject | 89.892.322 nguồn đọc | $2.472.955.364,07).",
                "• Total Trips = SUM(trip_count) | Total Revenue = SUM(total_amount) | Revenue per Trip = Total Revenue / Total Trips.",
                "• Valid Passengers (G5): chỉ cộng passenger_count BETWEEN 1 AND 6; NULL/0/>6 (đa số là Flex Fare payment_code=0) được tách vào nhóm Unknown.",
                "• Tip Rate % (Card): tính riêng cho Credit Card (payment_code = 1) và fare_amount > 0 => SUM(tip_amount) / SUM(fare_amount) (tránh lệch do giao dịch tiền mặt không ghi nhận tip).",
                "• Avg Speed (mph): chỉ tính trên chuyến hợp lệ (0 < distance <= 100 mi, duration >= 1 phút, tốc độ <= 100 mph) => SUM(distance) / (SUM(duration)/60).",
                "• TC27 (Dedup): khử 5 dòng trùng nghiệp vụ hoàn toàn (20 cột) đẩy vào stg.yellow_trip_reject với mã DUPLICATE_ROW.",
                "• TC28 (Distance Invalid): KHÔNG reject chuyến distance <= 0 / NULL ở Staging; giữ lại DDS và ánh xạ vào dim_distance_band = 'Invalid' (1.852.642 chuyến = 2,16%).",
                "• Schema Evolution (TC23): cột cbd_congestion_fee được điền 0.0 cho năm 2024 và giữ giá trị thực tế cho năm 2025 (bắt đầu thu phí từ 01/2025).",
                "• Chú ý phân tích Payment/Rate Code: payment_code = -1 và 5 đều có tên 'Unknown'; rate_code_id = -1 và 99 đều có tên 'Unknown' — SQL luôn GROUP BY cả mã và tên.",
            ],
        ),
    ]
    pages.append((p4_meta, p4_vis))

    return pages


def build_pbix(input_pbix: Path, output_pbix: Path) -> None:
    pages = build_pages()
    page_order = [p_meta["name"] for p_meta, _ in pages]

    report_json = {
        "$schema": SCHEMA_REPORT,
        "themeCollection": {
            "baseTheme": {
                "name": "Fluent2-CY26SU11",
                "reportVersionAtImport": {"visual": "2.15.0", "report": "3.4.0", "page": "2.3.1"},
                "type": "SharedResources",
            },
            "customTheme": {
                "name": "NYC_Taxi_DW",
                "reportVersionAtImport": {"visual": "2.15.0", "report": "3.4.0", "page": "2.3.1"},
                "type": "RegisteredResources",
            },
        },
        "objects": {
            "section": [
                {"properties": {"verticalAlignment": {"expr": {"Literal": {"Value": "'Top'"}}}}}
            ]
        },
        "resourcePackages": [
            {
                "name": "SharedResources",
                "type": "SharedResources",
                "items": [
                    {
                        "name": "Fluent2-CY26SU11",
                        "path": "BaseThemes/Fluent2-CY26SU11.json",
                        "type": "BaseTheme",
                    }
                ],
            },
            {
                "name": "RegisteredResources",
                "type": "RegisteredResources",
                "items": [
                    {
                        "name": "NYC_Taxi_DW",
                        "path": THEME_REL,
                        "type": "CustomTheme",
                    }
                ],
            },
        ],
        "settings": {
            "useStylableVisualContainerHeader": True,
            "exportDataMode": "AllowSummarized",
            "defaultDrillFilterOtherVisuals": True,
            "allowChangeFilterTypes": True,
            "useEnhancedTooltips": True,
            "useDefaultAggregateDisplayName": True,
        },
        "linguisticSchemaSyncVersion": 0,
    }

    pages_json = {
        "$schema": SCHEMA_PAGES,
        "pageOrder": page_order,
        "activePageName": page_order[0],
    }

    theme_bytes = THEME_SRC.read_bytes()

    tmp_out = output_pbix.with_suffix(".pbix.tmp")
    with zipfile.ZipFile(input_pbix, "r") as zin, zipfile.ZipFile(
        tmp_out, "w", compression=zipfile.ZIP_DEFLATED
    ) as zout:
        # Preserve non-report parts verbatim (DataModel, Version, Metadata, Settings, DiagramLayout, BaseThemes, [Content_Types].xml)
        # Skip old Report/definition/* and SecurityBindings (Power BI regenerates SecurityBindings when saving un-signed report edits)
        for item in zin.infolist():
            name = item.filename
            if name.startswith("Report/definition/"):
                continue
            if name == f"Report/StaticResources/RegisteredResources/{THEME_REL}":
                continue
            if name == "SecurityBindings":
                continue
            zout.writestr(item, zin.read(name))

        # Write custom theme
        zout.writestr(f"Report/StaticResources/RegisteredResources/{THEME_REL}", theme_bytes)

        # Write PBIR v2.0.0 report definition
        zout.writestr(
            "Report/definition/version.json",
            json.dumps(
                {
                    "$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/versionMetadata/1.0.0/schema.json",
                    "version": "2.0.0",
                },
                indent=2,
            ).encode("utf-8"),
        )
        zout.writestr(
            "Report/definition/report.json",
            json.dumps(report_json, ensure_ascii=False, indent=2).encode("utf-8"),
        )
        zout.writestr(
            "Report/definition/pages/pages.json",
            json.dumps(pages_json, ensure_ascii=False, indent=2).encode("utf-8"),
        )

        total_visuals = 0
        for p_meta, p_vis in pages:
            p_dir = f"Report/definition/pages/{p_meta['name']}"
            zout.writestr(
                f"{p_dir}/page.json",
                json.dumps(p_meta, ensure_ascii=False, indent=2).encode("utf-8"),
            )
            for v in p_vis:
                v_path = f"{p_dir}/visuals/{v['name']}/visual.json"
                zout.writestr(v_path, json.dumps(v, ensure_ascii=False, indent=2).encode("utf-8"))
                total_visuals += 1

    shutil.move(str(tmp_out), str(output_pbix))
    print(f"[PBIX] Built {output_pbix} | {len(pages)} pages | {total_visuals} visuals | {output_pbix.stat().st_size/1024:.1f} KB")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(ROOT / "NYC_Taxi_Dashboard.pbix"))
    parser.add_argument("--output", default=str(ROOT / "NYC_Taxi_Dashboard_Full.pbix"))
    args = parser.parse_args()
    build_pbix(Path(args.input), Path(args.output))
