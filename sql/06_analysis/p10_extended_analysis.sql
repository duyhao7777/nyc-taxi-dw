-- ============================================================================
-- P10: PHAN TICH MO RONG #1-#4 (READ-ONLY) - NYCTaxi_DW (schema dds)
-- ============================================================================
-- Muc dich : Phuc vu yeu cau phan tich mo rong MR1, MR2, MR3, MR4.
-- Tinh chat: CHI DOC (ONLY SELECT - khong CREATE/ALTER/INSERT/UPDATE/DELETE/DROP).
-- Tuong thich: Chay dong tren CA ban 6 ky lan ban full 2 nam (24 thang)
--              ma KHONG can sua SQL (khong hardcode danh sach ky).
-- Dong nhat cong thuc SSAS P11:
--   * Total Trips            = SUM(CAST(trip_count AS BIGINT))
--   * Total Revenue          = SUM(CAST(total_amount AS DECIMAL(19,4)))
--   * Avg Distance (Valid)   = trip_distance > 0 AND trip_distance <= 100
--   * Tip Rate % (Card)      = payment_code = 1 AND fare_amount > 0:
--                              SUM(tip_amount) / NULLIF(SUM(fare_amount), 0)
--   * Avg Speed (mph)        = trip_distance > 0 AND trip_distance <= 100
--                              AND trip_duration >= 1
--                              AND trip_distance * 60 <= 100 * trip_duration:
--                              SUM(trip_distance) / NULLIF(SUM(trip_duration)/60.0, 0)
--   * Payment grouping       = luon GROUP BY (payment_code, payment_name)
--                              vi payment_code = -1 va 5 deu co ten 'Unknown'.
-- ============================================================================

USE NYCTaxi_DW;
GO
SET NOCOUNT ON;
GO

-- ============================================================================
-- [Q0] TONG QUAN & KIEM CHUNG KPI TOAN KHO (DOI CHIEU SSAS P11)
-- ============================================================================
SELECT
    COUNT(DISTINCT CONCAT(d.year_num, '-', RIGHT('0' + CAST(d.month_num AS VARCHAR(2)), 2))) AS loaded_periods,
    MIN(CONCAT(d.year_num, '-', RIGHT('0' + CAST(d.month_num AS VARCHAR(2)), 2)))            AS min_period,
    MAX(CONCAT(d.year_num, '-', RIGHT('0' + CAST(d.month_num AS VARCHAR(2)), 2)))            AS max_period,
    SUM(CAST(f.trip_count AS BIGINT))                                                        AS total_trips,
    CAST(ROUND(SUM(CAST(f.total_amount AS DECIMAL(19,4))), 2) AS DECIMAL(19,2))              AS total_revenue_usd,
    CAST(ROUND(
        SUM(CAST(f.total_amount AS DECIMAL(19,4)))
        / NULLIF(SUM(CAST(f.trip_count AS BIGINT)), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS revenue_per_trip_usd,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                 THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                          THEN CAST(f.trip_count AS BIGINT) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_distance_valid_mi,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                         THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                          THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS tip_rate_card_pct,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                  AND f.trip_duration >= 1
                  AND f.trip_distance * 60 <= 100 * f.trip_duration
                 THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END)
        / NULLIF(
            SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                      AND f.trip_duration >= 1
                      AND f.trip_distance * 60 <= 100 * f.trip_duration
                     THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) / 60.0,
            0.0
        ),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_speed_mph
FROM dds.fact_trip f
JOIN dds.dim_date d          ON d.date_key = f.date_key
JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key;
GO

-- ============================================================================
-- [Q1] MR1a: TY LE TIEN BOA (CARD) & VAN TOC TRUNG BINH THEO BIEU PHI (RATE CODE)
-- ============================================================================
SELECT
    rc.rate_code_id,
    rc.rate_code_name,
    SUM(CAST(f.trip_count AS BIGINT))                                                        AS total_trips,
    CAST(ROUND(SUM(CAST(f.total_amount AS DECIMAL(19,4))), 2) AS DECIMAL(19,2))              AS total_revenue_usd,
    SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
             THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)                                   AS card_fare_pos_trips,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                         THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                          THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS tip_rate_card_pct,
    SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
              AND f.trip_duration >= 1
              AND f.trip_distance * 60 <= 100 * f.trip_duration
             THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)                                   AS speed_valid_trips,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                  AND f.trip_duration >= 1
                  AND f.trip_distance * 60 <= 100 * f.trip_duration
                 THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END)
        / NULLIF(
            SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                      AND f.trip_duration >= 1
                      AND f.trip_distance * 60 <= 100 * f.trip_duration
                     THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) / 60.0,
            0.0
        ),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_speed_mph,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                 THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                          THEN CAST(f.trip_count AS BIGINT) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_distance_valid_mi
FROM dds.fact_trip f
JOIN dds.dim_rate_code rc    ON rc.rate_code_key = f.rate_code_key
JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
GROUP BY rc.rate_code_id, rc.rate_code_name
ORDER BY total_trips DESC;
GO

-- ============================================================================
-- [Q2] MR1b: TY LE TIEN BOA (CARD) & VAN TOC TRUNG BINH THEO QUAN DON (BOROUGH)
-- ============================================================================
SELECT
    COALESCE(pu.borough, N'Unknown')                                                         AS pickup_borough,
    SUM(CAST(f.trip_count AS BIGINT))                                                        AS total_trips,
    CAST(ROUND(SUM(CAST(f.total_amount AS DECIMAL(19,4))), 2) AS DECIMAL(19,2))              AS total_revenue_usd,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                         THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                          THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS tip_rate_card_pct,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                  AND f.trip_duration >= 1
                  AND f.trip_distance * 60 <= 100 * f.trip_duration
                 THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END)
        / NULLIF(
            SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                      AND f.trip_duration >= 1
                      AND f.trip_distance * 60 <= 100 * f.trip_duration
                     THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) / 60.0,
            0.0
        ),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_speed_mph,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                 THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                          THEN CAST(f.trip_count AS BIGINT) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_distance_valid_mi
FROM dds.fact_trip f
JOIN dds.dim_location pu     ON pu.location_key = f.pu_location_key
JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
GROUP BY COALESCE(pu.borough, N'Unknown')
ORDER BY total_trips DESC;
GO

-- ============================================================================
-- [Q3] MR1c: TY LE TIEN BOA (CARD) & VAN TOC TRUNG BINH THEO KHUNG GIO (TIME_BAND)
-- ============================================================================
SELECT
    t.time_band_order,
    t.time_band,
    SUM(CAST(f.trip_count AS BIGINT))                                                        AS total_trips,
    CAST(ROUND(SUM(CAST(f.total_amount AS DECIMAL(19,4))), 2) AS DECIMAL(19,2))              AS total_revenue_usd,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                         THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                          THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS tip_rate_card_pct,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                  AND f.trip_duration >= 1
                  AND f.trip_distance * 60 <= 100 * f.trip_duration
                 THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END)
        / NULLIF(
            SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                      AND f.trip_duration >= 1
                      AND f.trip_distance * 60 <= 100 * f.trip_duration
                     THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) / 60.0,
            0.0
        ),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_speed_mph,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                 THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                          THEN CAST(f.trip_count AS BIGINT) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_distance_valid_mi
FROM dds.fact_trip f
JOIN dds.dim_time t          ON t.time_key = f.pickup_time_key
JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
GROUP BY t.time_band_order, t.time_band
ORDER BY t.time_band_order;
GO

-- ============================================================================
-- [Q4] MR1d: TY LE TIEN BOA (CARD) & VAN TOC TRUNG BINH THEO GIO DON (0..23)
-- ============================================================================
SELECT
    t.hour_num,
    SUM(CAST(f.trip_count AS BIGINT))                                                        AS total_trips,
    CAST(ROUND(SUM(CAST(f.total_amount AS DECIMAL(19,4))), 2) AS DECIMAL(19,2))              AS total_revenue_usd,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                         THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END)
        / NULLIF(SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                          THEN CAST(f.fare_amount AS DECIMAL(19,4)) ELSE 0 END), 0),
        2
    ) AS DECIMAL(10,2))                                                                      AS tip_rate_card_pct,
    CAST(ROUND(
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                  AND f.trip_duration >= 1
                  AND f.trip_distance * 60 <= 100 * f.trip_duration
                 THEN CAST(f.trip_distance AS FLOAT) ELSE 0.0 END)
        / NULLIF(
            SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                      AND f.trip_duration >= 1
                      AND f.trip_distance * 60 <= 100 * f.trip_duration
                     THEN CAST(f.trip_duration AS FLOAT) ELSE 0.0 END) / 60.0,
            0.0
        ),
        2
    ) AS DECIMAL(10,2))                                                                      AS avg_speed_mph
FROM dds.fact_trip f
JOIN dds.dim_time t          ON t.time_key = f.pickup_time_key
JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
GROUP BY t.hour_num
ORDER BY t.hour_num;
GO

-- ============================================================================
-- [Q5] MR2a: CAU PHAN DOANH THU THANG 5 VS THANG 6 QUA CAC NAM (TONG HOP)
--            (Day du 10 cot tien te thuc te trong dds.fact_trip)
-- ============================================================================
WITH m56 AS (
    SELECT
        d.year_num,
        d.month_num,
        SUM(CAST(f.trip_count AS BIGINT))                                        AS total_trips,
        SUM(CAST(f.total_amount AS DECIMAL(19,4)))                               AS total_revenue,
        SUM(CAST(f.fare_amount AS DECIMAL(19,4)))                                AS fare_amount,
        SUM(CAST(f.tip_amount AS DECIMAL(19,4)))                                 AS tip_amount,
        SUM(CAST(f.tolls_amount AS DECIMAL(19,4)))                               AS tolls_amount,
        SUM(CAST(f.congestion_surcharge AS DECIMAL(19,4)))                       AS congestion_surcharge,
        SUM(CAST(f.extra AS DECIMAL(19,4)))                                      AS extra,
        SUM(CAST(f.mta_tax AS DECIMAL(19,4)))                                    AS mta_tax,
        SUM(CAST(f.improvement_surcharge AS DECIMAL(19,4)))                      AS improvement_surcharge,
        SUM(CAST(f.airport_fee AS DECIMAL(19,4)))                                AS airport_fee,
        SUM(CAST(f.cbd_congestion_fee AS DECIMAL(19,4)))                         AS cbd_congestion_fee
    FROM dds.fact_trip f
    JOIN dds.dim_date d ON d.date_key = f.date_key
    WHERE d.month_num IN (5, 6)
    GROUP BY d.year_num, d.month_num
)
SELECT
    year_num,
    month_num,
    total_trips,
    CAST(ROUND(total_revenue, 2) AS DECIMAL(19,2))                               AS total_revenue,
    CAST(ROUND(fare_amount, 2) AS DECIMAL(19,2))                                 AS fare_amount,
    CAST(ROUND(tip_amount, 2) AS DECIMAL(19,2))                                  AS tip_amount,
    CAST(ROUND(tolls_amount, 2) AS DECIMAL(19,2))                                AS tolls_amount,
    CAST(ROUND(congestion_surcharge, 2) AS DECIMAL(19,2))                        AS congestion_surcharge,
    CAST(ROUND(extra, 2) AS DECIMAL(19,2))                                       AS extra,
    CAST(ROUND(mta_tax, 2) AS DECIMAL(19,2))                                     AS mta_tax,
    CAST(ROUND(improvement_surcharge, 2) AS DECIMAL(19,2))                       AS improvement_surcharge,
    CAST(ROUND(airport_fee, 2) AS DECIMAL(19,2))                                 AS airport_fee,
    CAST(ROUND(cbd_congestion_fee, 2) AS DECIMAL(19,2))                          AS cbd_congestion_fee,
    CAST(ROUND(total_revenue / NULLIF(total_trips, 0), 2) AS DECIMAL(10,2))      AS rev_per_trip
FROM m56
ORDER BY year_num, month_num;
GO

-- ============================================================================
-- [Q6] MR2b: SO SANH THANG 5 VS THANG 6 THEO QUAN DON (BOROUGH) QUA CAC NAM
-- ============================================================================
WITH b56 AS (
    SELECT
        d.year_num,
        COALESCE(pu.borough, N'Unknown')                                         AS pickup_borough,
        d.month_num,
        SUM(CAST(f.trip_count AS BIGINT))                                        AS total_trips,
        SUM(CAST(f.total_amount AS DECIMAL(19,4)))                               AS total_revenue,
        SUM(CAST(f.fare_amount AS DECIMAL(19,4)))                                AS fare_amount,
        SUM(CAST(f.tip_amount AS DECIMAL(19,4)))                                 AS tip_amount,
        SUM(CAST(f.tolls_amount AS DECIMAL(19,4)))                               AS tolls_amount,
        SUM(CAST(f.congestion_surcharge AS DECIMAL(19,4)))                       AS congestion_surcharge,
        SUM(CAST(f.airport_fee AS DECIMAL(19,4)))                                AS airport_fee,
        SUM(CAST(f.cbd_congestion_fee AS DECIMAL(19,4)))                         AS cbd_congestion_fee,
        SUM(CAST(COALESCE(f.extra, 0) + COALESCE(f.mta_tax, 0) + COALESCE(f.improvement_surcharge, 0) AS DECIMAL(19,4))) AS other_surcharges
    FROM dds.fact_trip f
    JOIN dds.dim_date d      ON d.date_key = f.date_key
    JOIN dds.dim_location pu ON pu.location_key = f.pu_location_key
    WHERE d.month_num IN (5, 6)
    GROUP BY d.year_num, COALESCE(pu.borough, N'Unknown'), d.month_num
)
SELECT
    COALESCE(m5.year_num, m6.year_num)                                           AS year_num,
    COALESCE(m5.pickup_borough, m6.pickup_borough)                               AS pickup_borough,
    COALESCE(m5.total_trips, 0)                                                  AS trips_m05,
    COALESCE(m6.total_trips, 0)                                                  AS trips_m06,
    CAST(ROUND(100.0 * (m6.total_trips - m5.total_trips) / NULLIF(m5.total_trips, 0), 2) AS DECIMAL(10,2)) AS trips_diff_pct,
    CAST(ROUND(COALESCE(m5.total_revenue, 0), 2) AS DECIMAL(19,2))               AS rev_m05,
    CAST(ROUND(COALESCE(m6.total_revenue, 0), 2) AS DECIMAL(19,2))               AS rev_m06,
    CAST(ROUND(COALESCE(m6.total_revenue, 0) - COALESCE(m5.total_revenue, 0), 2) AS DECIMAL(19,2)) AS rev_diff_usd,
    CAST(ROUND(100.0 * (m6.total_revenue - m5.total_revenue) / NULLIF(m5.total_revenue, 0), 2) AS DECIMAL(10,2)) AS rev_diff_pct,
    CAST(ROUND(COALESCE(m6.fare_amount, 0) - COALESCE(m5.fare_amount, 0), 2) AS DECIMAL(19,2)) AS delta_fare,
    CAST(ROUND(COALESCE(m6.tip_amount, 0) - COALESCE(m5.tip_amount, 0), 2) AS DECIMAL(19,2)) AS delta_tip,
    CAST(ROUND(COALESCE(m6.tolls_amount, 0) - COALESCE(m5.tolls_amount, 0), 2) AS DECIMAL(19,2)) AS delta_tolls,
    CAST(ROUND(COALESCE(m6.congestion_surcharge, 0) - COALESCE(m5.congestion_surcharge, 0), 2) AS DECIMAL(19,2)) AS delta_congestion,
    CAST(ROUND(COALESCE(m6.airport_fee, 0) - COALESCE(m5.airport_fee, 0), 2) AS DECIMAL(19,2)) AS delta_airport_fee,
    CAST(ROUND(COALESCE(m6.cbd_congestion_fee, 0) - COALESCE(m5.cbd_congestion_fee, 0), 2) AS DECIMAL(19,2)) AS delta_cbd_fee,
    CAST(ROUND(COALESCE(m6.other_surcharges, 0) - COALESCE(m5.other_surcharges, 0), 2) AS DECIMAL(19,2)) AS delta_other_surcharges
FROM (SELECT * FROM b56 WHERE month_num = 5) m5
FULL OUTER JOIN (SELECT * FROM b56 WHERE month_num = 6) m6
    ON m5.year_num = m6.year_num AND m5.pickup_borough = m6.pickup_borough
ORDER BY year_num, COALESCE(m5.total_revenue, m6.total_revenue) DESC;
GO

-- ============================================================================
-- [Q7] MR2c: SO SANH THANG 5 VS THANG 6 THEO BIEU PHI (RATE CODE) QUA CAC NAM
-- ============================================================================
WITH r56 AS (
    SELECT
        d.year_num,
        rc.rate_code_id,
        rc.rate_code_name,
        d.month_num,
        SUM(CAST(f.trip_count AS BIGINT))                                        AS total_trips,
        SUM(CAST(f.total_amount AS DECIMAL(19,4)))                               AS total_revenue,
        SUM(CAST(f.fare_amount AS DECIMAL(19,4)))                                AS fare_amount,
        SUM(CAST(f.tip_amount AS DECIMAL(19,4)))                                 AS tip_amount,
        SUM(CAST(f.tolls_amount AS DECIMAL(19,4)))                               AS tolls_amount,
        SUM(CAST(f.congestion_surcharge AS DECIMAL(19,4)))                       AS congestion_surcharge,
        SUM(CAST(f.airport_fee AS DECIMAL(19,4)))                                AS airport_fee,
        SUM(CAST(f.cbd_congestion_fee AS DECIMAL(19,4)))                         AS cbd_congestion_fee,
        SUM(CAST(COALESCE(f.extra, 0) + COALESCE(f.mta_tax, 0) + COALESCE(f.improvement_surcharge, 0) AS DECIMAL(19,4))) AS other_surcharges
    FROM dds.fact_trip f
    JOIN dds.dim_date d      ON d.date_key = f.date_key
    JOIN dds.dim_rate_code rc ON rc.rate_code_key = f.rate_code_key
    WHERE d.month_num IN (5, 6)
    GROUP BY d.year_num, rc.rate_code_id, rc.rate_code_name, d.month_num
)
SELECT
    COALESCE(m5.year_num, m6.year_num)                                           AS year_num,
    COALESCE(m5.rate_code_id, m6.rate_code_id)                                   AS rate_code_id,
    COALESCE(m5.rate_code_name, m6.rate_code_name)                               AS rate_code_name,
    COALESCE(m5.total_trips, 0)                                                  AS trips_m05,
    COALESCE(m6.total_trips, 0)                                                  AS trips_m06,
    CAST(ROUND(100.0 * (m6.total_trips - m5.total_trips) / NULLIF(m5.total_trips, 0), 2) AS DECIMAL(10,2)) AS trips_diff_pct,
    CAST(ROUND(COALESCE(m5.total_revenue, 0), 2) AS DECIMAL(19,2))               AS rev_m05,
    CAST(ROUND(COALESCE(m6.total_revenue, 0), 2) AS DECIMAL(19,2))               AS rev_m06,
    CAST(ROUND(COALESCE(m6.total_revenue, 0) - COALESCE(m5.total_revenue, 0), 2) AS DECIMAL(19,2)) AS rev_diff_usd,
    CAST(ROUND(100.0 * (m6.total_revenue - m5.total_revenue) / NULLIF(m5.total_revenue, 0), 2) AS DECIMAL(10,2)) AS rev_diff_pct,
    CAST(ROUND(COALESCE(m6.fare_amount, 0) - COALESCE(m5.fare_amount, 0), 2) AS DECIMAL(19,2)) AS delta_fare,
    CAST(ROUND(COALESCE(m6.tip_amount, 0) - COALESCE(m5.tip_amount, 0), 2) AS DECIMAL(19,2)) AS delta_tip,
    CAST(ROUND(COALESCE(m6.tolls_amount, 0) - COALESCE(m5.tolls_amount, 0), 2) AS DECIMAL(19,2)) AS delta_tolls,
    CAST(ROUND(COALESCE(m6.cbd_congestion_fee, 0) - COALESCE(m5.cbd_congestion_fee, 0), 2) AS DECIMAL(19,2)) AS delta_cbd_fee
FROM (SELECT * FROM r56 WHERE month_num = 5) m5
FULL OUTER JOIN (SELECT * FROM r56 WHERE month_num = 6) m6
    ON m5.year_num = m6.year_num AND m5.rate_code_id = m6.rate_code_id
ORDER BY year_num, COALESCE(m5.total_revenue, m6.total_revenue) DESC;
GO

-- ============================================================================
-- [Q8] MR2d: SO SANH THANG 5 VS THANG 6 THEO HINH THUC THANH TOAN
--            (Bat buoc GROUP BY ca payment_code, payment_name)
-- ============================================================================
WITH p56 AS (
    SELECT
        d.year_num,
        pt.payment_code,
        pt.payment_name,
        d.month_num,
        SUM(CAST(f.trip_count AS BIGINT))                                        AS total_trips,
        SUM(CAST(f.total_amount AS DECIMAL(19,4)))                               AS total_revenue,
        SUM(CAST(f.fare_amount AS DECIMAL(19,4)))                                AS fare_amount,
        SUM(CAST(f.tip_amount AS DECIMAL(19,4)))                                 AS tip_amount,
        SUM(CAST(f.tolls_amount AS DECIMAL(19,4)))                               AS tolls_amount,
        SUM(CAST(f.congestion_surcharge AS DECIMAL(19,4)))                       AS congestion_surcharge,
        SUM(CAST(f.airport_fee AS DECIMAL(19,4)))                                AS airport_fee,
        SUM(CAST(f.cbd_congestion_fee AS DECIMAL(19,4)))                         AS cbd_congestion_fee,
        SUM(CAST(COALESCE(f.extra, 0) + COALESCE(f.mta_tax, 0) + COALESCE(f.improvement_surcharge, 0) AS DECIMAL(19,4))) AS other_surcharges
    FROM dds.fact_trip f
    JOIN dds.dim_date d          ON d.date_key = f.date_key
    JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
    WHERE d.month_num IN (5, 6)
    GROUP BY d.year_num, pt.payment_code, pt.payment_name, d.month_num
)
SELECT
    COALESCE(m5.year_num, m6.year_num)                                           AS year_num,
    COALESCE(m5.payment_code, m6.payment_code)                                   AS payment_code,
    COALESCE(m5.payment_name, m6.payment_name)                                   AS payment_name,
    COALESCE(m5.total_trips, 0)                                                  AS trips_m05,
    COALESCE(m6.total_trips, 0)                                                  AS trips_m06,
    CAST(ROUND(100.0 * (m6.total_trips - m5.total_trips) / NULLIF(m5.total_trips, 0), 2) AS DECIMAL(10,2)) AS trips_diff_pct,
    CAST(ROUND(COALESCE(m5.total_revenue, 0), 2) AS DECIMAL(19,2))               AS rev_m05,
    CAST(ROUND(COALESCE(m6.total_revenue, 0), 2) AS DECIMAL(19,2))               AS rev_m06,
    CAST(ROUND(COALESCE(m6.total_revenue, 0) - COALESCE(m5.total_revenue, 0), 2) AS DECIMAL(19,2)) AS rev_diff_usd,
    CAST(ROUND(100.0 * (m6.total_revenue - m5.total_revenue) / NULLIF(m5.total_revenue, 0), 2) AS DECIMAL(10,2)) AS rev_diff_pct,
    CAST(ROUND(COALESCE(m6.fare_amount, 0) - COALESCE(m5.fare_amount, 0), 2) AS DECIMAL(19,2)) AS delta_fare,
    CAST(ROUND(COALESCE(m6.tip_amount, 0) - COALESCE(m5.tip_amount, 0), 2) AS DECIMAL(19,2)) AS delta_tip,
    CAST(ROUND(COALESCE(m6.cbd_congestion_fee, 0) - COALESCE(m5.cbd_congestion_fee, 0), 2) AS DECIMAL(19,2)) AS delta_cbd_fee
FROM (SELECT * FROM p56 WHERE month_num = 5) m5
FULL OUTER JOIN (SELECT * FROM p56 WHERE month_num = 6) m6
    ON m5.year_num = m6.year_num AND m5.payment_code = m6.payment_code
ORDER BY year_num, COALESCE(m5.total_revenue, m6.total_revenue) DESC;
GO

-- ============================================================================
-- [Q9] MR3: PHAN RA BIEN DONG DOANH THU / CHUYEN THEO KY (MoM & YoY DONG)
-- ============================================================================
WITH monthly AS (
    SELECT
        d.year_num,
        d.month_num,
        DATEFROMPARTS(d.year_num, d.month_num, 1)                                AS month_start,
        CONCAT(d.year_num, '-', RIGHT('0' + CAST(d.month_num AS VARCHAR(2)), 2)) AS period_key,
        SUM(CAST(f.trip_count AS BIGINT))                                        AS total_trips,
        SUM(CAST(f.total_amount AS DECIMAL(19,4)))                               AS total_revenue,
        SUM(CAST(f.fare_amount AS DECIMAL(19,4)))                                AS sum_fare,
        SUM(CAST(f.tip_amount AS DECIMAL(19,4)))                                 AS sum_tip_all,
        SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                 THEN CAST(f.tip_amount AS DECIMAL(19,4)) ELSE 0 END)            AS sum_tip_card,
        SUM(CASE WHEN pt.payment_code = 1 AND f.fare_amount > 0
                 THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)                   AS card_fare_pos_trips,
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                 THEN CAST(f.trip_distance AS DECIMAL(19,4)) ELSE 0 END)         AS sum_dist_valid,
        SUM(CASE WHEN f.trip_distance > 0 AND f.trip_distance <= 100
                 THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)                   AS dist_valid_trips,
        SUM(CAST(f.tolls_amount AS DECIMAL(19,4)))                               AS sum_tolls,
        SUM(CAST(f.congestion_surcharge AS DECIMAL(19,4)))                       AS sum_congestion,
        SUM(CAST(f.airport_fee AS DECIMAL(19,4)))                                AS sum_airport_fee,
        SUM(CAST(f.cbd_congestion_fee AS DECIMAL(19,4)))                         AS sum_cbd_fee,
        SUM(CAST(COALESCE(f.extra, 0) + COALESCE(f.mta_tax, 0) + COALESCE(f.improvement_surcharge, 0) AS DECIMAL(19,4))) AS sum_other_fees
    FROM dds.fact_trip f
    JOIN dds.dim_date d          ON d.date_key = f.date_key
    JOIN dds.dim_payment_type pt ON pt.payment_key = f.payment_key
    GROUP BY d.year_num, d.month_num
),
m_avg AS (
    SELECT
        year_num,
        month_num,
        month_start,
        period_key,
        total_trips,
        total_revenue,
        total_revenue / NULLIF(total_trips, 0)                                   AS rev_per_trip,
        sum_fare / NULLIF(total_trips, 0)                                        AS avg_fare,
        sum_tip_all / NULLIF(total_trips, 0)                                     AS avg_tip_all,
        sum_tip_card / NULLIF(card_fare_pos_trips, 0)                            AS avg_tip_card,
        sum_dist_valid / NULLIF(dist_valid_trips, 0)                             AS avg_dist_valid,
        sum_tolls / NULLIF(total_trips, 0)                                       AS avg_tolls,
        sum_congestion / NULLIF(total_trips, 0)                                  AS avg_congestion,
        sum_airport_fee / NULLIF(total_trips, 0)                                 AS avg_airport_fee,
        sum_cbd_fee / NULLIF(total_trips, 0)                                     AS avg_cbd_fee,
        sum_other_fees / NULLIF(total_trips, 0)                                  AS avg_other_fees
    FROM monthly
)
SELECT
    c.period_key,
    c.total_trips,
    CAST(ROUND(c.total_revenue, 2) AS DECIMAL(19,2))                             AS total_revenue_usd,
    CAST(ROUND(c.rev_per_trip, 2) AS DECIMAL(10,2))                              AS revenue_per_trip,
    CAST(ROUND(c.avg_fare, 2) AS DECIMAL(10,2))                                  AS avg_fare,
    CAST(ROUND(c.avg_tip_all, 2) AS DECIMAL(10,2))                               AS avg_tip_all,
    CAST(ROUND(c.avg_tip_card, 2) AS DECIMAL(10,2))                              AS avg_tip_card,
    CAST(ROUND(c.avg_dist_valid, 2) AS DECIMAL(10,2))                            AS avg_distance_valid_mi,
    CAST(ROUND(c.avg_tolls, 2) AS DECIMAL(10,2))                                 AS avg_tolls,
    CAST(ROUND(c.avg_congestion, 2) AS DECIMAL(10,2))                            AS avg_congestion,
    CAST(ROUND(c.avg_airport_fee, 2) AS DECIMAL(10,2))                           AS avg_airport_fee,
    CAST(ROUND(c.avg_cbd_fee, 2) AS DECIMAL(10,2))                               AS avg_cbd_fee,
    -- Chenh lech so voi thang lien ke (MoM - chi hien khi co thang truoc)
    CAST(ROUND(c.rev_per_trip - pm.rev_per_trip, 2) AS DECIMAL(10,2))            AS delta_rpt_mom,
    CAST(ROUND(c.avg_fare - pm.avg_fare, 2) AS DECIMAL(10,2))                    AS delta_fare_mom,
    CAST(ROUND(c.avg_tip_all - pm.avg_tip_all, 2) AS DECIMAL(10,2))              AS delta_tip_mom,
    CAST(ROUND(c.avg_cbd_fee - pm.avg_cbd_fee, 2) AS DECIMAL(10,2))              AS delta_cbd_mom,
    -- Chenh lech & % dong gop so voi cung ky nam truoc (YoY - chi hien khi co nam truoc)
    CAST(ROUND(c.rev_per_trip - py.rev_per_trip, 2) AS DECIMAL(10,2))            AS delta_rpt_yoy,
    CAST(ROUND(100.0 * (c.rev_per_trip - py.rev_per_trip) / NULLIF(py.rev_per_trip, 0), 2) AS DECIMAL(10,2)) AS rpt_yoy_pct,
    CAST(ROUND(c.avg_fare - py.avg_fare, 2) AS DECIMAL(10,2))                    AS delta_fare_yoy,
    CAST(ROUND(c.avg_tip_all - py.avg_tip_all, 2) AS DECIMAL(10,2))              AS delta_tip_yoy,
    CAST(ROUND(c.avg_cbd_fee - py.avg_cbd_fee, 2) AS DECIMAL(10,2))              AS delta_cbd_yoy,
    CAST(ROUND(
        100.0 * (c.avg_fare - py.avg_fare) / NULLIF(c.rev_per_trip - py.rev_per_trip, 0),
        2
    ) AS DECIMAL(10,2))                                                          AS share_fare_of_yoy_delta_pct,
    CAST(ROUND(
        100.0 * (c.avg_cbd_fee - py.avg_cbd_fee) / NULLIF(c.rev_per_trip - py.rev_per_trip, 0),
        2
    ) AS DECIMAL(10,2))                                                          AS share_cbd_of_yoy_delta_pct
FROM m_avg c
LEFT JOIN m_avg pm ON pm.month_start = DATEADD(MONTH, -1, c.month_start)
LEFT JOIN m_avg py ON py.month_start = DATEADD(YEAR,  -1, c.month_start)
ORDER BY c.year_num, c.month_num;
GO

-- ============================================================================
-- [Q10] MR4a: TANG TRUONG MoM (THANG LIEN KE) & YoY (CUNG KY NAM TRUOC)
--             (Chi tinh khi ca 2 ky deu co du lieu - dung DATEADD dong)
-- ============================================================================
WITH m AS (
    SELECT
        d.year_num,
        d.month_num,
        DATEFROMPARTS(d.year_num, d.month_num, 1)                                AS month_start,
        CONCAT(d.year_num, '-', RIGHT('0' + CAST(d.month_num AS VARCHAR(2)), 2)) AS period_key,
        SUM(CAST(f.trip_count AS BIGINT))                                        AS total_trips,
        SUM(CAST(f.total_amount AS DECIMAL(19,4)))                               AS total_revenue
    FROM dds.fact_trip f
    JOIN dds.dim_date d ON d.date_key = f.date_key
    GROUP BY d.year_num, d.month_num
)
SELECT
    c.period_key,
    c.total_trips,
    CAST(ROUND(c.total_revenue, 2) AS DECIMAL(19,2))                             AS total_revenue_usd,
    pm.period_key                                                                AS prev_month_key,
    pm.total_trips                                                               AS prev_month_trips,
    CAST(ROUND(pm.total_revenue, 2) AS DECIMAL(19,2))                            AS prev_month_revenue_usd,
    CAST(ROUND(100.0 * (c.total_trips - pm.total_trips) / NULLIF(pm.total_trips, 0), 2) AS DECIMAL(10,2))     AS mom_trips_pct,
    CAST(ROUND(100.0 * (c.total_revenue - pm.total_revenue) / NULLIF(pm.total_revenue, 0), 2) AS DECIMAL(10,2)) AS mom_revenue_pct,
    py.period_key                                                                AS prev_year_key,
    py.total_trips                                                               AS prev_year_trips,
    CAST(ROUND(py.total_revenue, 2) AS DECIMAL(19,2))                            AS prev_year_revenue_usd,
    CAST(ROUND(100.0 * (c.total_trips - py.total_trips) / NULLIF(py.total_trips, 0), 2) AS DECIMAL(10,2))     AS yoy_trips_pct,
    CAST(ROUND(100.0 * (c.total_revenue - py.total_revenue) / NULLIF(py.total_revenue, 0), 2) AS DECIMAL(10,2)) AS yoy_revenue_pct
FROM m c
LEFT JOIN m pm ON pm.month_start = DATEADD(MONTH, -1, c.month_start)
LEFT JOIN m py ON py.month_start = DATEADD(YEAR,  -1, c.month_start)
ORDER BY c.year_num, c.month_num;
GO

-- ============================================================================
-- [Q11] MR4b: TONG HOP TY LE CHUYEN BAT THUONG TRONG DDS & LOG ETL (META)
-- ============================================================================
SELECT
    COALESCE(
        CONCAT(d.year_num, '-', RIGHT('0' + CAST(d.month_num AS VARCHAR(2)), 2)),
        'ALL_PERIODS'
    )                                                                            AS period_key,
    SUM(CAST(f.trip_count AS BIGINT))                                            AS total_trips,
    SUM(CASE WHEN f.trip_distance IS NULL OR f.trip_distance <= 0
             THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)                       AS dist_le_zero_or_null,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN f.trip_distance IS NULL OR f.trip_distance <= 0
                         THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)
        / NULLIF(SUM(CAST(f.trip_count AS BIGINT)), 0),
        2
    ) AS DECIMAL(10,2))                                                          AS dist_le_zero_pct,
    SUM(CASE WHEN f.trip_distance > 100
             THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)                       AS dist_gt_100,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN f.trip_distance > 100
                         THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)
        / NULLIF(SUM(CAST(f.trip_count AS BIGINT)), 0),
        4
    ) AS DECIMAL(10,4))                                                          AS dist_gt_100_pct,
    SUM(CASE WHEN f.fare_amount IS NULL OR f.fare_amount <= 0
             THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)                       AS fare_le_zero_or_null,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN f.fare_amount IS NULL OR f.fare_amount <= 0
                         THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)
        / NULLIF(SUM(CAST(f.trip_count AS BIGINT)), 0),
        2
    ) AS DECIMAL(10,2))                                                          AS fare_le_zero_pct,
    SUM(CASE WHEN f.trip_duration IS NULL OR f.trip_duration < 1
             THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)                       AS duration_lt_1m,
    CAST(ROUND(
        100.0 * SUM(CASE WHEN f.trip_duration IS NULL OR f.trip_duration < 1
                         THEN CAST(f.trip_count AS BIGINT) ELSE 0 END)
        / NULLIF(SUM(CAST(f.trip_count AS BIGINT)), 0),
        2
    ) AS DECIMAL(10,2))                                                          AS duration_lt_1m_pct
FROM dds.fact_trip f
JOIN dds.dim_date d ON d.date_key = f.date_key
GROUP BY ROLLUP(CONCAT(d.year_num, '-', RIGHT('0' + CAST(d.month_num AS VARCHAR(2)), 2)))
ORDER BY CASE WHEN GROUPING(CONCAT(d.year_num, '-', RIGHT('0' + CAST(d.month_num AS VARCHAR(2)), 2))) = 1 THEN 1 ELSE 0 END,
         period_key;
GO

-- [Q11b] Tong hop log ETL tu meta.etl_batch & meta.etl_error_log (neu ton tai)
IF OBJECT_ID(N'meta.etl_batch', N'U') IS NOT NULL
BEGIN
    SELECT
        b.period_key,
        b.layer,
        b.target_table,
        b.status,
        b.rows_read,
        b.rows_loaded,
        b.rows_rejected,
        CAST(ROUND(100.0 * COALESCE(b.rows_rejected, 0) / NULLIF(b.rows_read, 0), 2) AS DECIMAL(10,2)) AS reject_pct,
        b.message
    FROM meta.etl_batch b
    WHERE b.target_table IN (N'stg.yellow_trip', N'dds.fact_trip')
    ORDER BY b.period_key, b.layer, b.batch_id;
END;
GO

IF OBJECT_ID(N'meta.etl_error_log', N'U') IS NOT NULL
BEGIN
    SELECT
        COUNT_BIG(*) AS total_etl_errors
    FROM meta.etl_error_log;
END;
GO
