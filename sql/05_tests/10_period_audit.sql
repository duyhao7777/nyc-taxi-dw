-- 10_period_audit.sql
-- Kiem tra chi tiet MOT ky du lieu: Staging, Reject, DDS, doanh thu, dung luong.
-- Chay kem 08_master_period_checks.sql (TC01-TC16, TC27, TC28).
-- Cach chay: doi '2024-01' thanh ky can xem (Replace All) roi chay tung batch.
-- Moi query la mot batch doc lap, danh dau bang dong "-- [Qxx]".

USE NYCTaxi_DW;
GO
-- [Q01] Nhat ky batch cua ky (thoi gian, so dong doc / nap / loai)
DECLARE @k CHAR(7)='2024-01';
SELECT b.batch_id, b.pipeline_name, b.target_table, b.status, b.rows_read, b.rows_loaded, b.rows_rejected,
       DATEDIFF(SECOND, b.start_time, b.end_time) AS seconds, b.message
FROM meta.etl_batch b WHERE b.period_key=@k ORDER BY b.batch_id;
GO
-- [Q02] So dong, khoang thoi gian va so ngay co du lieu o Staging
DECLARE @k CHAR(7)='2024-01';
SELECT COUNT_BIG(*) AS n, MIN(pickup_datetime) AS min_pickup, MAX(pickup_datetime) AS max_pickup,
       MAX(dropoff_datetime) AS max_dropoff, COUNT(DISTINCT CONVERT(DATE,pickup_datetime)) AS days_with_data,
       DAY(EOMONTH(CONVERT(DATE,@k+'-01'))) AS days_in_month,
       COUNT(DISTINCT source_file) AS files, COUNT(DISTINCT batch_id) AS batches,
       (SELECT COUNT_BIG(*) FROM stg.yellow_trip WHERE source_file<>'yellow_tripdata_'+@k+'.parquet' OR source_file IS NULL) AS other_period_rows
FROM stg.yellow_trip WHERE source_file='yellow_tripdata_'+@k+'.parquet';
GO
-- [Q03] Dong vi pham tung quy tac con sot trong Staging (tat ca phai = 0)
DECLARE @k CHAR(7)='2024-01';
DECLARE @d1 DATE=CONVERT(DATE,@k+'-01');
SELECT COALESCE(SUM(CASE WHEN pickup_datetime IS NULL OR dropoff_datetime IS NULL THEN 1 ELSE 0 END),0) AS invalid_datetime,
       COALESCE(SUM(CASE WHEN dropoff_datetime<=pickup_datetime THEN 1 ELSE 0 END),0) AS dropoff_le_pickup,
       COALESCE(SUM(CASE WHEN DATEDIFF_BIG(SECOND,pickup_datetime,dropoff_datetime)>86400 THEN 1 ELSE 0 END),0) AS duration_exceeds_24h,
       COALESCE(SUM(CASE WHEN pickup_datetime<@d1 OR pickup_datetime>=DATEADD(MONTH,1,@d1) THEN 1 ELSE 0 END),0) AS out_of_period,
       COALESCE(SUM(CASE WHEN fare_amount<0 THEN 1 ELSE 0 END),0) AS negative_fare,
       COALESCE(SUM(CASE WHEN total_amount<0 OR total_amount>1000 THEN 1 ELSE 0 END),0) AS invalid_total
FROM stg.yellow_trip WHERE source_file='yellow_tripdata_'+@k+'.parquet';
GO
-- [Q04] Reject theo to hop ly do
DECLARE @k CHAR(7)='2024-01';
SELECT reject_reason, COUNT_BIG(*) AS n, SUM(total_amount) AS total_amount
FROM stg.yellow_trip_reject WHERE source_file='yellow_tripdata_'+@k+'.parquet'
GROUP BY reject_reason ORDER BY n DESC;
GO
-- [Q05] Tong tung cot so o Staging / Reject / Fact (Source = Staging + Reject; Staging = Fact)
DECLARE @k CHAR(7)='2024-01';
DECLARE @sf VARCHAR(255)='yellow_tripdata_'+@k+'.parquet';
SELECT 'staging' AS layer, COUNT_BIG(*) AS n, SUM(CONVERT(BIGINT,passenger_count)) AS passenger_count, SUM(trip_distance) AS trip_distance,
       SUM(fare_amount) AS fare_amount, SUM(extra) AS extra, SUM(mta_tax) AS mta_tax, SUM(tip_amount) AS tip_amount, SUM(tolls_amount) AS tolls_amount,
       SUM(improvement_surcharge) AS improvement_surcharge, SUM(total_amount) AS total_amount, SUM(congestion_surcharge) AS congestion_surcharge,
       SUM(airport_fee) AS airport_fee, SUM(cbd_congestion_fee) AS cbd_congestion_fee
FROM stg.yellow_trip WHERE source_file=@sf
UNION ALL
SELECT 'reject', COUNT_BIG(*), SUM(CONVERT(BIGINT,passenger_count)), SUM(trip_distance), SUM(fare_amount), SUM(extra), SUM(mta_tax), SUM(tip_amount), SUM(tolls_amount),
       SUM(improvement_surcharge), SUM(total_amount), SUM(congestion_surcharge), SUM(airport_fee), SUM(cbd_congestion_fee)
FROM stg.yellow_trip_reject WHERE source_file=@sf
UNION ALL
SELECT 'fact', COUNT_BIG(*), SUM(CONVERT(BIGINT,passenger_count)), SUM(trip_distance), SUM(fare_amount), SUM(extra), SUM(mta_tax), SUM(tip_amount), SUM(tolls_amount),
       SUM(improvement_surcharge), SUM(total_amount), SUM(congestion_surcharge), SUM(airport_fee), SUM(cbd_congestion_fee)
FROM dds.fact_trip WHERE period_key=@k;
GO
-- [Q06] Gia tri thieu / bat thuong duoc GIU LAI o Staging (thong tin, khong phai loi)
DECLARE @k CHAR(7)='2024-01';
SELECT SUM(CASE WHEN passenger_count IS NULL THEN 1 ELSE 0 END) AS passenger_null,
       SUM(CASE WHEN passenger_count=0 THEN 1 ELSE 0 END) AS passenger_zero,
       SUM(CASE WHEN passenger_count>6 THEN 1 ELSE 0 END) AS passenger_gt_6,
       SUM(CASE WHEN rate_code_id IS NULL THEN 1 ELSE 0 END) AS rate_code_null,
       SUM(CASE WHEN rate_code_id=99 THEN 1 ELSE 0 END) AS rate_code_99,
       SUM(CASE WHEN store_and_fwd_flag IS NULL THEN 1 ELSE 0 END) AS store_flag_null,
       SUM(CASE WHEN trip_distance IS NULL THEN 1 ELSE 0 END) AS distance_null,
       SUM(CASE WHEN trip_distance<=0 THEN 1 ELSE 0 END) AS distance_le_0,
       SUM(CASE WHEN trip_distance>100 THEN 1 ELSE 0 END) AS distance_gt_100,
       MAX(trip_distance) AS max_distance,
       SUM(CASE WHEN fare_amount=0 THEN 1 ELSE 0 END) AS fare_zero,
       SUM(CASE WHEN total_amount=0 THEN 1 ELSE 0 END) AS total_zero,
       MAX(total_amount) AS max_total,
       SUM(CASE WHEN DATEDIFF(SECOND,pickup_datetime,dropoff_datetime)<60 THEN 1 ELSE 0 END) AS under_1_min,
       SUM(CASE WHEN DATEDIFF(SECOND,pickup_datetime,dropoff_datetime)>10800 THEN 1 ELSE 0 END) AS over_3_hours,
       SUM(CASE WHEN trip_distance<=100 AND trip_distance*3600.0/NULLIF(DATEDIFF(SECOND,pickup_datetime,dropoff_datetime),0)>100 THEN 1 ELSE 0 END) AS speed_gt_100mph,
       SUM(CASE WHEN pu_location_id IN (264,265) OR do_location_id IN (264,265) THEN 1 ELSE 0 END) AS unknown_zone,
       SUM(CASE WHEN tip_amount<0 OR extra<0 OR mta_tax<0 OR tolls_amount<0 OR improvement_surcharge<0
                  OR congestion_surcharge<0 OR airport_fee<0 OR cbd_congestion_fee<0 THEN 1 ELSE 0 END) AS negative_component,
       SUM(CASE WHEN cbd_congestion_fee<>0 THEN 1 ELSE 0 END) AS cbd_fee_rows,
       SUM(CASE WHEN CONVERT(DATE,dropoff_datetime)>EOMONTH(CONVERT(DATE,@k+'-01')) THEN 1 ELSE 0 END) AS dropoff_next_month
FROM stg.yellow_trip WHERE source_file='yellow_tripdata_'+@k+'.parquet';
GO
-- [Q07] Hinh thuc thanh toan: hop le, bi loai, doanh thu
DECLARE @k CHAR(7)='2024-01';
DECLARE @sf VARCHAR(255)='yellow_tripdata_'+@k+'.parquet';
SELECT x.payment_type, MAX(p.payment_name) AS payment_name, SUM(x.v) AS valid_rows, SUM(x.r) AS reject_rows, SUM(x.rev) AS revenue
FROM (SELECT payment_type, COUNT_BIG(*) AS v, CONVERT(BIGINT,0) AS r, SUM(total_amount) AS rev FROM stg.yellow_trip WHERE source_file=@sf GROUP BY payment_type
      UNION ALL SELECT payment_type, 0, COUNT_BIG(*), 0 FROM stg.yellow_trip_reject WHERE source_file=@sf GROUP BY payment_type) x
LEFT JOIN dds.dim_payment_type p ON p.payment_code=x.payment_type
GROUP BY x.payment_type ORDER BY x.payment_type;
GO
-- [Q08] Ma nguon khong co trong dimension (se bi dua vao dong Unknown o DDS)
DECLARE @k CHAR(7)='2024-01';
DECLARE @sf VARCHAR(255)='yellow_tripdata_'+@k+'.parquet';
SELECT 'vendor_id' AS col, CONVERT(VARCHAR(20),s.vendor_id) AS code, COUNT_BIG(*) AS n FROM stg.yellow_trip s
 WHERE s.source_file=@sf AND NOT EXISTS(SELECT 1 FROM dds.dim_vendor d WHERE d.vendor_code=s.vendor_id) GROUP BY s.vendor_id
UNION ALL SELECT 'payment_type', CONVERT(VARCHAR(20),s.payment_type), COUNT_BIG(*) FROM stg.yellow_trip s
 WHERE s.source_file=@sf AND NOT EXISTS(SELECT 1 FROM dds.dim_payment_type d WHERE d.payment_code=s.payment_type) GROUP BY s.payment_type
UNION ALL SELECT 'rate_code_id', CONVERT(VARCHAR(20),s.rate_code_id), COUNT_BIG(*) FROM stg.yellow_trip s
 WHERE s.source_file=@sf AND NOT EXISTS(SELECT 1 FROM dds.dim_rate_code d WHERE d.rate_code_id=s.rate_code_id) GROUP BY s.rate_code_id
UNION ALL SELECT 'pu_location_id', CONVERT(VARCHAR(20),s.pu_location_id), COUNT_BIG(*) FROM stg.yellow_trip s
 WHERE s.source_file=@sf AND NOT EXISTS(SELECT 1 FROM dds.dim_location d WHERE d.location_id=s.pu_location_id) GROUP BY s.pu_location_id
UNION ALL SELECT 'do_location_id', CONVERT(VARCHAR(20),s.do_location_id), COUNT_BIG(*) FROM stg.yellow_trip s
 WHERE s.source_file=@sf AND NOT EXISTS(SELECT 1 FROM dds.dim_location d WHERE d.location_id=s.do_location_id) GROUP BY s.do_location_id;
GO
-- [Q09] So chuyen va doanh thu theo ngay (tu Fact)
DECLARE @k CHAR(7)='2024-01';
SELECT d.full_date, COUNT_BIG(*) AS trips, SUM(f.total_amount) AS revenue
FROM dds.fact_trip f JOIN dds.dim_date d ON d.date_key=f.date_key
WHERE f.period_key=@k GROUP BY d.full_date ORDER BY d.full_date;
GO
-- [Q10] Doanh thu theo nhom khoang cach (Fact + dim_distance_band)
DECLARE @k CHAR(7)='2024-01';
SELECT b.band_name, COUNT_BIG(*) AS trips, SUM(f.total_amount) AS revenue
FROM dds.fact_trip f JOIN dds.dim_distance_band b ON b.distance_band_key=f.distance_band_key
WHERE f.period_key=@k GROUP BY b.band_name, b.band_order ORDER BY b.band_order;
GO
-- [Q11] Theo nhom hanh khach (Fact + dim_passenger_group)
DECLARE @k CHAR(7)='2024-01';
SELECT g.group_name, COUNT_BIG(*) AS trips, SUM(f.total_amount) AS revenue
FROM dds.fact_trip f JOIN dds.dim_passenger_group g ON g.passenger_group_key=f.passenger_group_key
WHERE f.period_key=@k GROUP BY g.group_name, g.group_order ORDER BY g.group_order;
GO
-- [Q12] Theo nha cung cap (Fact + dim_vendor)
DECLARE @k CHAR(7)='2024-01';
SELECT v.vendor_code, v.vendor_name, COUNT_BIG(*) AS trips, SUM(f.total_amount) AS revenue
FROM dds.fact_trip f JOIN dds.dim_vendor v ON v.vendor_key=f.vendor_key
WHERE f.period_key=@k GROUP BY v.vendor_code, v.vendor_name ORDER BY trips DESC;
GO
-- [Q13] Theo quan don khach (Fact + dim_location)
DECLARE @k CHAR(7)='2024-01';
SELECT l.borough, COUNT_BIG(*) AS trips, SUM(f.total_amount) AS revenue
FROM dds.fact_trip f JOIN dds.dim_location l ON l.location_key=f.pu_location_key
WHERE f.period_key=@k GROUP BY l.borough ORDER BY trips DESC;
GO
-- [Q14] So tung dong Fact voi Staging: gia tri goc va khoa chieu co anh xa dung khong (tat ca phai = 0)
DECLARE @k CHAR(7)='2024-01';
SELECT COUNT_BIG(*) AS joined_rows,
  SUM(x.value_diff) AS value_diff,
  SUM(CASE WHEN dd.full_date=CONVERT(DATE,s.pickup_datetime) THEN 0 ELSE 1 END) AS pickup_date_diff,
  SUM(CASE WHEN de.full_date=CONVERT(DATE,s.dropoff_datetime) THEN 0 ELSE 1 END) AS dropoff_date_diff,
  SUM(CASE WHEN tp.hour_num=DATEPART(HOUR,s.pickup_datetime) AND tp.minute_num=DATEPART(MINUTE,s.pickup_datetime) THEN 0 ELSE 1 END) AS pickup_time_diff,
  SUM(CASE WHEN tq.hour_num=DATEPART(HOUR,s.dropoff_datetime) AND tq.minute_num=DATEPART(MINUTE,s.dropoff_datetime) THEN 0 ELSE 1 END) AS dropoff_time_diff,
  SUM(CASE WHEN pu.location_id=s.pu_location_id OR pu.location_id=-1 AND (s.pu_location_id IS NULL OR s.pu_location_id NOT BETWEEN 1 AND 265) THEN 0 ELSE 1 END) AS pu_location_diff,
  SUM(CASE WHEN dl.location_id=s.do_location_id OR dl.location_id=-1 AND (s.do_location_id IS NULL OR s.do_location_id NOT BETWEEN 1 AND 265) THEN 0 ELSE 1 END) AS do_location_diff,
  SUM(CASE WHEN v.vendor_code=s.vendor_id OR v.vendor_code=-1 AND (s.vendor_id IS NULL OR s.vendor_id NOT IN (1,2,6,7)) THEN 0 ELSE 1 END) AS vendor_diff,
  SUM(CASE WHEN p.payment_code=s.payment_type OR p.payment_code=-1 AND (s.payment_type IS NULL OR s.payment_type NOT BETWEEN 0 AND 6) THEN 0 ELSE 1 END) AS payment_diff,
  SUM(CASE WHEN r.rate_code_id=s.rate_code_id OR r.rate_code_id=-1 AND (s.rate_code_id IS NULL OR s.rate_code_id NOT IN (1,2,3,4,5,6,99)) THEN 0 ELSE 1 END) AS rate_code_diff,
  SUM(CASE WHEN s.passenger_count BETWEEN g.min_passengers AND g.max_passengers OR g.group_name='Unknown' AND (s.passenger_count IS NULL OR s.passenger_count=0 OR s.passenger_count>6) THEN 0 ELSE 1 END) AS passenger_group_diff,
  SUM(CASE WHEN b.band_name<>'Invalid' AND s.trip_distance>0 AND s.trip_distance>=b.min_distance AND (s.trip_distance<b.max_distance OR s.trip_distance=100 AND b.max_distance=100)
             OR b.band_name='Invalid' AND (s.trip_distance IS NULL OR s.trip_distance<=0 OR s.trip_distance>100) THEN 0 ELSE 1 END) AS distance_band_diff
FROM dds.fact_trip f
JOIN stg.yellow_trip s ON s.stg_trip_id=f.stg_trip_id
CROSS APPLY (SELECT CASE WHEN EXISTS(SELECT s.pickup_datetime,s.dropoff_datetime,s.vendor_id,s.rate_code_id,s.payment_type,s.passenger_count,s.trip_distance,s.fare_amount,s.extra,s.mta_tax,s.tip_amount,s.tolls_amount,s.improvement_surcharge,s.total_amount,s.congestion_surcharge,s.airport_fee,s.cbd_congestion_fee
                EXCEPT SELECT f.pickup_datetime,f.dropoff_datetime,f.vendor_id,f.rate_code_id,f.payment_type,f.passenger_count,f.trip_distance,f.fare_amount,f.extra,f.mta_tax,f.tip_amount,f.tolls_amount,f.improvement_surcharge,f.total_amount,f.congestion_surcharge,f.airport_fee,f.cbd_congestion_fee) THEN 1 ELSE 0 END AS value_diff) x
LEFT JOIN dds.dim_date dd ON dd.date_key=f.date_key
LEFT JOIN dds.dim_date de ON de.date_key=f.dropoff_date_key
LEFT JOIN dds.dim_time tp ON tp.time_key=f.pickup_time_key
LEFT JOIN dds.dim_time tq ON tq.time_key=f.dropoff_time_key
LEFT JOIN dds.dim_location pu ON pu.location_key=f.pu_location_key
LEFT JOIN dds.dim_location dl ON dl.location_key=f.do_location_key
LEFT JOIN dds.dim_vendor v ON v.vendor_key=f.vendor_key
LEFT JOIN dds.dim_payment_type p ON p.payment_key=f.payment_key
LEFT JOIN dds.dim_rate_code r ON r.rate_code_key=f.rate_code_key
LEFT JOIN dds.dim_passenger_group g ON g.passenger_group_key=f.passenger_group_key
LEFT JOIN dds.dim_distance_band b ON b.distance_band_key=f.distance_band_key
WHERE f.period_key=@k;
GO
-- [Q15] total_amount so voi tong cac khoan thanh phan (thong tin: nguon TLC co the lech san)
DECLARE @k CHAR(7)='2024-01';
SELECT SUM(CASE WHEN ABS(d)>0.01 THEN 1 ELSE 0 END) AS diff_rows, SUM(d) AS diff_amount
FROM (SELECT total_amount-(fare_amount+extra+mta_tax+tip_amount+tolls_amount+improvement_surcharge+congestion_surcharge+airport_fee+cbd_congestion_fee) AS d
      FROM stg.yellow_trip WHERE source_file='yellow_tripdata_'+@k+'.parquet') x;
GO
-- [Q16] Dung luong tung bang (MB)
SELECT SCHEMA_NAME(t.schema_id)+'.'+t.name AS tbl, SUM(CASE WHEN p.index_id IN (0,1) THEN p.row_count ELSE 0 END) AS n,
       CONVERT(DECIMAL(12,2),SUM(CASE WHEN p.index_id IN (0,1) THEN p.used_page_count ELSE 0 END)/128.0) AS data_mb,
       CONVERT(DECIMAL(12,2),SUM(CASE WHEN p.index_id>1 THEN p.used_page_count ELSE 0 END)/128.0) AS index_mb,
       CONVERT(DECIMAL(12,2),SUM(p.reserved_page_count)/128.0) AS reserved_mb
FROM sys.tables t JOIN sys.dm_db_partition_stats p ON p.object_id=t.object_id
WHERE SCHEMA_NAME(t.schema_id)+'.'+t.name IN ('stg.yellow_trip','stg.yellow_trip_reject','dds.fact_trip')
GROUP BY t.schema_id,t.name ORDER BY reserved_mb DESC;
GO
-- [Q17] Dung luong file database (MB): cap phat va thuc dung
SELECT name, type_desc, CONVERT(DECIMAL(12,2),size/128.0) AS size_mb,
       CONVERT(DECIMAL(12,2),FILEPROPERTY(name,'SpaceUsed')/128.0) AS used_mb
FROM sys.database_files ORDER BY type;
GO
