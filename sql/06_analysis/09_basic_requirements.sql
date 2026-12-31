-- 09_basic_requirements.sql
-- Task P09: Truy van SQL cho cac yeu cau co ban #1-#5, #7-#8 (Yeu cau #6 la Dashboard - P12).
-- Phu trach: Hieu | Phoi hop: Cuong (KPI / DDS)
-- Tuong thich moi pham vi ky (6 ky, 8 ky hoac 24 thang) va tranh tran kieu so BIGINT / DECIMAL(18,2).
-- LUU Y: tat ca chuoi literal deu ASCII de khong loi encoding khi chay tren Windows / Docker.
--
-- Cach chay bang Docker (CLI):
--   docker exec mage-taxi python /home/src/scripts/run_sql_file.py /home/src/sql/06_analysis/09_basic_requirements.sql
-- Cach chay bang SSMS / VS Code:
--   Mo file, ket noi NYCTaxi_DW, sua 3 tham so ben duoi neu can loc ky, roi bam Execute (F5).

USE NYCTaxi_DW;
GO
SET NOCOUNT ON;

-- ============================================================================
-- THAM SO LOC (de NULL neu muon lay toan bo cac ky da nap trong dds.fact_trip)
-- ============================================================================
DECLARE @period_from CHAR(7) = NULL;   -- vi du: '2024-01'
DECLARE @period_to   CHAR(7) = NULL;   -- vi du: '2025-12'
DECLARE @top_n       INT     = 10;     -- so tuyen pho bien muon lay o #7

-- ============================================================================
-- 0. PHAM VI DU LIEU DANG TRUY VAN (COVERAGE)
--    Xac nhan danh sach ky va tong dong thuc te truoc khi doc ket qua #1-#8
-- ============================================================================
SELECT
    N'0_coverage' AS query_id,
    f.period_key,
    COUNT_BIG(f.trip_count) AS trips,
    CAST(SUM(CAST(f.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS revenue_usd,
    MIN(d.full_date) AS min_pickup_date,
    MAX(d.full_date) AS max_pickup_date
FROM dds.fact_trip f
JOIN dds.dim_date d ON d.date_key = f.date_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY f.period_key
ORDER BY f.period_key;

-- ============================================================================
-- #1. TRIPS VA HANH KHACH THEO CAP DO: NGAY -> THANG -> NAM (G5)
--     Luu y G5: chi cong passenger_count trong khoang 1..6 vao valid_passengers;
--     cac gia tri NULL / 0 / > 6 duoc tach rieng thanh unknown_passenger_trips.
-- ============================================================================
-- #1a. Theo NAM
SELECT
    N'1a_trips_passengers_by_year' AS query_id,
    d.year_num,
    COUNT_BIG(f.trip_count) AS trips,
    SUM(CASE WHEN f.passenger_count BETWEEN 1 AND 6
             THEN CAST(f.passenger_count AS BIGINT) ELSE 0 END) AS valid_passengers,
    SUM(CASE WHEN pg.group_name = N'Unknown'
             THEN CAST(1 AS BIGINT) ELSE 0 END) AS unknown_passenger_trips,
    CAST(
        100.0 * SUM(CASE WHEN pg.group_name = N'Unknown' THEN CAST(1 AS BIGINT) ELSE 0 END)
        / NULLIF(COUNT_BIG(f.trip_count), 0)
        AS DECIMAL(6,2)
    ) AS unknown_passenger_pct
FROM dds.fact_trip f
JOIN dds.dim_date d ON d.date_key = f.date_key
JOIN dds.dim_passenger_group pg ON pg.passenger_group_key = f.passenger_group_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY d.year_num
ORDER BY d.year_num;

-- #1b. Theo THANG
SELECT
    N'1b_trips_passengers_by_month' AS query_id,
    d.year_num,
    d.month_num,
    COUNT_BIG(f.trip_count) AS trips,
    SUM(CASE WHEN f.passenger_count BETWEEN 1 AND 6
             THEN CAST(f.passenger_count AS BIGINT) ELSE 0 END) AS valid_passengers,
    SUM(CASE WHEN pg.group_name = N'Unknown'
             THEN CAST(1 AS BIGINT) ELSE 0 END) AS unknown_passenger_trips,
    CAST(
        100.0 * SUM(CASE WHEN pg.group_name = N'Unknown' THEN CAST(1 AS BIGINT) ELSE 0 END)
        / NULLIF(COUNT_BIG(f.trip_count), 0)
        AS DECIMAL(6,2)
    ) AS unknown_passenger_pct
FROM dds.fact_trip f
JOIN dds.dim_date d ON d.date_key = f.date_key
JOIN dds.dim_passenger_group pg ON pg.passenger_group_key = f.passenger_group_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY d.year_num, d.month_num
ORDER BY d.year_num, d.month_num;

-- #1c. Theo NGAY (co the loc @period_from/@period_to de xem gon hon)
SELECT
    N'1c_trips_passengers_by_day' AS query_id,
    d.full_date,
    d.year_num,
    d.month_num,
    d.day_num,
    COUNT_BIG(f.trip_count) AS trips,
    SUM(CASE WHEN f.passenger_count BETWEEN 1 AND 6
             THEN CAST(f.passenger_count AS BIGINT) ELSE 0 END) AS valid_passengers,
    SUM(CASE WHEN pg.group_name = N'Unknown'
             THEN CAST(1 AS BIGINT) ELSE 0 END) AS unknown_passenger_trips
FROM dds.fact_trip f
JOIN dds.dim_date d ON d.date_key = f.date_key
JOIN dds.dim_passenger_group pg ON pg.passenger_group_key = f.passenger_group_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY d.full_date, d.year_num, d.month_num, d.day_num
ORDER BY d.full_date;

-- ============================================================================
-- #2. DOANH THU THEO BOROUGH (PICKUP) x VENDOR THEO THOI DIEM
--     Tach 2 muc: #2a theo nam/thang, #2b theo khung gio (time_band) & gio (hour)
--     Luu y: borough gom ca 5 quan + EWR, Unknown, N/A theo danh muc 265 zones.
-- ============================================================================
-- #2a. Borough x Vendor x Nam x Thang
SELECT
    N'2a_revenue_borough_vendor_month' AS query_id,
    d.year_num,
    d.month_num,
    COALESCE(pl.borough, N'Unknown') AS pickup_borough,
    v.vendor_code,
    v.vendor_name,
    COUNT_BIG(f.trip_count) AS trips,
    CAST(SUM(CAST(f.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS revenue_usd,
    CAST(
        SUM(CAST(f.total_amount AS DECIMAL(18,2))) / NULLIF(COUNT_BIG(f.trip_count), 0)
        AS DECIMAL(10,2)
    ) AS revenue_per_trip_usd
FROM dds.fact_trip f
JOIN dds.dim_date d ON d.date_key = f.date_key
JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
JOIN dds.dim_vendor v ON v.vendor_key = f.vendor_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY d.year_num, d.month_num, COALESCE(pl.borough, N'Unknown'), v.vendor_code, v.vendor_name
ORDER BY d.year_num, d.month_num, pickup_borough, v.vendor_code;

-- #2b. Borough x Vendor x Khung gio (time_band)
SELECT
    N'2b_revenue_borough_vendor_timeband' AS query_id,
    COALESCE(pl.borough, N'Unknown') AS pickup_borough,
    v.vendor_code,
    v.vendor_name,
    t.time_band_order,
    t.time_band,
    COUNT_BIG(f.trip_count) AS trips,
    CAST(SUM(CAST(f.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS revenue_usd
FROM dds.fact_trip f
JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
JOIN dds.dim_vendor v ON v.vendor_key = f.vendor_key
JOIN dds.dim_time t ON t.time_key = f.pickup_time_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY COALESCE(pl.borough, N'Unknown'), v.vendor_code, v.vendor_name, t.time_band_order, t.time_band
ORDER BY pickup_borough, v.vendor_code, t.time_band_order;

-- ============================================================================
-- #3. HINH THUC THANH TOAN (PAYMENT TYPE) THEO BOROUGH x THANG
--     Gom du ma 0 (Flex Fare), 1 (Credit card), 2 (Cash), 3 (No charge),
--     4 (Dispute), 5 (Unknown), 6 (Voided trip) va -1 (Unknown lookup/NULL).
-- ============================================================================
SELECT
    N'3_payment_borough_month' AS query_id,
    d.year_num,
    d.month_num,
    COALESCE(pl.borough, N'Unknown') AS pickup_borough,
    pay.payment_code,
    pay.payment_name,
    COUNT_BIG(f.trip_count) AS trips,
    CAST(SUM(CAST(f.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS revenue_usd,
    CAST(
        100.0 * COUNT_BIG(f.trip_count)
        / NULLIF(SUM(COUNT_BIG(f.trip_count)) OVER (
            PARTITION BY d.year_num, d.month_num, COALESCE(pl.borough, N'Unknown')
        ), 0)
        AS DECIMAL(6,2)
    ) AS trip_share_pct_in_borough_month
FROM dds.fact_trip f
JOIN dds.dim_date d ON d.date_key = f.date_key
JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
JOIN dds.dim_payment_type pay ON pay.payment_key = f.payment_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY d.year_num, d.month_num, COALESCE(pl.borough, N'Unknown'), pay.payment_code, pay.payment_name
ORDER BY d.year_num, d.month_num, pickup_borough, pay.payment_code;

-- ============================================================================
-- #4. LUOT PICKUP / DROPOFF THEO GIO, NGAY TRONG TUAN, THANG
--     Tach ro 2 vai tro: date_key/pickup_time_key cho Pickup
--     va dropoff_date_key/dropoff_time_key cho Dropoff.
-- ============================================================================
-- #4a. Theo gio trong ngay (0..23) va khung gio
;WITH pu_hour AS (
    SELECT t.hour_num, t.time_band, t.time_band_order, COUNT_BIG(*) AS pickup_trips
    FROM dds.fact_trip f
    JOIN dds.dim_time t ON t.time_key = f.pickup_time_key
    WHERE (@period_from IS NULL OR f.period_key >= @period_from)
      AND (@period_to   IS NULL OR f.period_key <= @period_to)
    GROUP BY t.hour_num, t.time_band, t.time_band_order
),
do_hour AS (
    SELECT t.hour_num, COUNT_BIG(*) AS dropoff_trips
    FROM dds.fact_trip f
    JOIN dds.dim_time t ON t.time_key = f.dropoff_time_key
    WHERE (@period_from IS NULL OR f.period_key >= @period_from)
      AND (@period_to   IS NULL OR f.period_key <= @period_to)
    GROUP BY t.hour_num
)
SELECT
    N'4a_pickup_dropoff_by_hour' AS query_id,
    p.hour_num,
    p.time_band,
    p.time_band_order,
    p.pickup_trips,
    COALESCE(q.dropoff_trips, 0) AS dropoff_trips
FROM pu_hour p
LEFT JOIN do_hour q ON q.hour_num = p.hour_num
ORDER BY p.hour_num;

-- #4b. Theo ngay trong tuan (1=Mon .. 7=Sun)
;WITH pu_dow AS (
    SELECT d.day_of_week, d.is_weekend, COUNT_BIG(*) AS pickup_trips
    FROM dds.fact_trip f
    JOIN dds.dim_date d ON d.date_key = f.date_key
    WHERE (@period_from IS NULL OR f.period_key >= @period_from)
      AND (@period_to   IS NULL OR f.period_key <= @period_to)
    GROUP BY d.day_of_week, d.is_weekend
),
do_dow AS (
    SELECT d.day_of_week, COUNT_BIG(*) AS dropoff_trips
    FROM dds.fact_trip f
    JOIN dds.dim_date d ON d.date_key = f.dropoff_date_key
    WHERE (@period_from IS NULL OR f.period_key >= @period_from)
      AND (@period_to   IS NULL OR f.period_key <= @period_to)
    GROUP BY d.day_of_week
)
SELECT
    N'4b_pickup_dropoff_by_dow' AS query_id,
    p.day_of_week,
    CASE p.day_of_week
        WHEN 1 THEN N'Mon' WHEN 2 THEN N'Tue' WHEN 3 THEN N'Wed'
        WHEN 4 THEN N'Thu' WHEN 5 THEN N'Fri' WHEN 6 THEN N'Sat'
        WHEN 7 THEN N'Sun'
    END AS day_name,
    p.is_weekend,
    p.pickup_trips,
    COALESCE(q.dropoff_trips, 0) AS dropoff_trips
FROM pu_dow p
LEFT JOIN do_dow q ON q.day_of_week = p.day_of_week
ORDER BY p.day_of_week;

-- #4c. Theo nam / thang (luu y dropoff co the lech sang thang sau voi chuyen qua nua dem cuoi thang)
;WITH pu_m AS (
    SELECT d.year_num, d.month_num, COUNT_BIG(*) AS pickup_trips
    FROM dds.fact_trip f
    JOIN dds.dim_date d ON d.date_key = f.date_key
    WHERE (@period_from IS NULL OR f.period_key >= @period_from)
      AND (@period_to   IS NULL OR f.period_key <= @period_to)
    GROUP BY d.year_num, d.month_num
),
do_m AS (
    SELECT d.year_num, d.month_num, COUNT_BIG(*) AS dropoff_trips
    FROM dds.fact_trip f
    JOIN dds.dim_date d ON d.date_key = f.dropoff_date_key
    WHERE (@period_from IS NULL OR f.period_key >= @period_from)
      AND (@period_to   IS NULL OR f.period_key <= @period_to)
    GROUP BY d.year_num, d.month_num
)
SELECT
    N'4c_pickup_dropoff_by_month' AS query_id,
    COALESCE(p.year_num, q.year_num) AS year_num,
    COALESCE(p.month_num, q.month_num) AS month_num,
    COALESCE(p.pickup_trips, 0) AS pickup_trips,
    COALESCE(q.dropoff_trips, 0) AS dropoff_trips
FROM pu_m p
FULL OUTER JOIN do_m q
    ON q.year_num = p.year_num AND q.month_num = p.month_num
ORDER BY year_num, month_num;

-- ============================================================================
-- #5. PHAN TICH PASSENGER_GROUP x RATE_CODE x DISTANCE_BAND (G3, G5, G8)
--     Bao gom ca nhom Unknown (passenger) va Invalid (distance <= 0 / NULL / > 100).
-- ============================================================================
SELECT
    N'5_passenger_rate_distance' AS query_id,
    pg.group_order,
    pg.group_name AS passenger_group,
    rc.rate_code_id,
    rc.rate_code_name,
    db.band_order,
    db.band_name AS distance_band,
    COUNT_BIG(f.trip_count) AS trips,
    CAST(SUM(CAST(f.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS revenue_usd,
    CAST(
        SUM(CAST(f.total_amount AS DECIMAL(18,2))) / NULLIF(COUNT_BIG(f.trip_count), 0)
        AS DECIMAL(10,2)
    ) AS avg_revenue_per_trip_usd,
    CAST(
        AVG(CASE WHEN db.band_name <> N'Invalid' THEN CAST(f.trip_distance AS FLOAT) END)
        AS DECIMAL(10,2)
    ) AS avg_valid_distance_miles
FROM dds.fact_trip f
JOIN dds.dim_passenger_group pg ON pg.passenger_group_key = f.passenger_group_key
JOIN dds.dim_rate_code rc ON rc.rate_code_key = f.rate_code_key
JOIN dds.dim_distance_band db ON db.distance_band_key = f.distance_band_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY pg.group_order, pg.group_name, rc.rate_code_id, rc.rate_code_name, db.band_order, db.band_name
ORDER BY pg.group_order, rc.rate_code_id, db.band_order;

-- ============================================================================
-- #7. TOP-N TUYEN DUONG PHO BIEN NHAT (CAP PICKUP -> DROPOFF)
--     #7a: gom ca ma 264/265/Unknown; #7b: chi cac tuyen xac dinh ro zone (loai 264, 265, -1)
-- ============================================================================
-- #7a. Top-N tuyen (bao gom tat ca zone)
SELECT TOP (@top_n)
    N'7a_top_routes_all' AS query_id,
    ROW_NUMBER() OVER (ORDER BY COUNT_BIG(f.trip_count) DESC, SUM(CAST(f.total_amount AS DECIMAL(18,2))) DESC) AS route_rank,
    pl.location_id AS pu_location_id,
    pl.borough AS pu_borough,
    pl.zone AS pu_zone,
    dl.location_id AS do_location_id,
    dl.borough AS do_borough,
    dl.zone AS do_zone,
    COUNT_BIG(f.trip_count) AS trips,
    CAST(SUM(CAST(f.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS revenue_usd,
    CAST(
        SUM(CAST(f.total_amount AS DECIMAL(18,2))) / NULLIF(COUNT_BIG(f.trip_count), 0)
        AS DECIMAL(10,2)
    ) AS avg_revenue_per_trip_usd
FROM dds.fact_trip f
JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
JOIN dds.dim_location dl ON dl.location_key = f.do_location_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
GROUP BY pl.location_id, pl.borough, pl.zone, dl.location_id, dl.borough, dl.zone
ORDER BY trips DESC, revenue_usd DESC;

-- #7b. Top-N tuyen xac dinh ro khu vuc (loai bo Unknown/N/A: location_id IN (-1, 264, 265))
SELECT TOP (@top_n)
    N'7b_top_routes_known_zones' AS query_id,
    ROW_NUMBER() OVER (ORDER BY COUNT_BIG(f.trip_count) DESC, SUM(CAST(f.total_amount AS DECIMAL(18,2))) DESC) AS route_rank,
    pl.location_id AS pu_location_id,
    pl.borough AS pu_borough,
    pl.zone AS pu_zone,
    dl.location_id AS do_location_id,
    dl.borough AS do_borough,
    dl.zone AS do_zone,
    COUNT_BIG(f.trip_count) AS trips,
    CAST(SUM(CAST(f.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS revenue_usd,
    CAST(
        SUM(CAST(f.total_amount AS DECIMAL(18,2))) / NULLIF(COUNT_BIG(f.trip_count), 0)
        AS DECIMAL(10,2)
    ) AS avg_revenue_per_trip_usd
FROM dds.fact_trip f
JOIN dds.dim_location pl ON pl.location_key = f.pu_location_key
JOIN dds.dim_location dl ON dl.location_key = f.do_location_key
WHERE (@period_from IS NULL OR f.period_key >= @period_from)
  AND (@period_to   IS NULL OR f.period_key <= @period_to)
  AND pl.location_id NOT IN (-1, 264, 265)
  AND dl.location_id NOT IN (-1, 264, 265)
GROUP BY pl.location_id, pl.borough, pl.zone, dl.location_id, dl.borough, dl.zone
ORDER BY trips DESC, revenue_usd DESC;

-- ============================================================================
-- #8. TONG DOANH THU (CO PHAN RA THANH PHAN VA DOI SOAT KHOP STAGING)
--     Kiem tra tong total_amount tu DDS khop 100% voi stg.yellow_trip.
--     Dung index IX_stg_yellow_trip_pickup va chi quet stg.yellow_trip 1 lan.
-- ============================================================================
DECLARE @d_from DATE = CASE WHEN @period_from IS NOT NULL THEN CONVERT(DATE, @period_from + '-01') END;
DECLARE @d_to   DATE = CASE WHEN @period_to   IS NOT NULL THEN DATEADD(MONTH, 1, CONVERT(DATE, @period_to + '-01')) END;

;WITH fact_agg AS (
    SELECT
        COUNT_BIG(f.trip_count) AS total_trips,
        CAST(SUM(CAST(f.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS total_revenue_usd,
        CAST(SUM(CAST(f.fare_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS sum_fare,
        CAST(SUM(CAST(f.tip_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS sum_tip,
        CAST(SUM(CAST(f.tolls_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS sum_tolls,
        CAST(SUM(CAST(f.mta_tax AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS sum_mta_tax,
        CAST(SUM(CAST(COALESCE(f.extra, 0) + COALESCE(f.improvement_surcharge, 0)
                    + COALESCE(f.congestion_surcharge, 0) + COALESCE(f.airport_fee, 0)
                    + COALESCE(f.cbd_congestion_fee, 0) AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS sum_total_surcharge
    FROM dds.fact_trip f
    WHERE (@period_from IS NULL OR f.period_key >= @period_from)
      AND (@period_to   IS NULL OR f.period_key <= @period_to)
),
stg_agg AS (
    SELECT
        COUNT_BIG(*) AS staging_trips,
        CAST(SUM(CAST(s.total_amount AS DECIMAL(18,2))) AS DECIMAL(18,2)) AS staging_revenue_usd
    FROM stg.yellow_trip s
    WHERE (@d_from IS NULL OR s.pickup_datetime >= @d_from)
      AND (@d_to   IS NULL OR s.pickup_datetime <  @d_to)
)
SELECT
    N'8_total_revenue_summary' AS query_id,
    COALESCE(@period_from, N'ALL') AS period_from,
    COALESCE(@period_to, N'ALL') AS period_to,
    fa.total_trips,
    sa.staging_trips,
    fa.total_revenue_usd,
    sa.staging_revenue_usd,
    CAST(fa.total_revenue_usd / NULLIF(fa.total_trips, 0) AS DECIMAL(10,2)) AS revenue_per_trip_usd,
    fa.sum_fare,
    fa.sum_tip,
    fa.sum_tolls,
    fa.sum_mta_tax,
    fa.sum_total_surcharge,
    CASE
        WHEN fa.total_trips = sa.staging_trips AND fa.total_revenue_usd = sa.staging_revenue_usd
        THEN 'PASS' ELSE 'FAIL'
    END AS reconcile_status
FROM fact_agg fa
CROSS JOIN stg_agg sa;
GO
