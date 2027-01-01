-- 11_purge_period.sql
-- XOA du lieu mot ky khoi Staging, Reject va Fact SAU KHI da kiem tra va ghi bao cao.
-- Chot an toan: dung lai (khong xoa gi) neu trong kho con du lieu cua ky khac.
-- Giu nguyen: 8 dimension, stg.taxi_zone, lich su meta.etl_batch.
-- etl_load_control chuyen sang 'Purged' de khong bao nham la kho con du lieu; van nap lai duoc.
-- Dung TRUNCATE vi ca 3 bang chi chua dung mot ky (nhanh, khong lam phinh log).

USE NYCTaxi_DW;
GO
SET XACT_ABORT ON;
DECLARE @k CHAR(7)='2024-01'; -- DOI TRUOC KHI CHAY
DECLARE @sf VARCHAR(255)='yellow_tripdata_'+@k+'.parquet';
IF EXISTS(SELECT 1 FROM stg.yellow_trip WHERE source_file IS NULL OR source_file<>@sf)
   OR EXISTS(SELECT 1 FROM stg.yellow_trip_reject WHERE source_file IS NULL OR source_file<>@sf)
   OR EXISTS(SELECT 1 FROM dds.fact_trip WHERE period_key IS NULL OR period_key<>@k)
    THROW 50001, 'Kho con du lieu cua ky khac - KHONG xoa.', 1;
BEGIN TRAN;
    TRUNCATE TABLE dds.fact_trip;
    TRUNCATE TABLE stg.yellow_trip;
    TRUNCATE TABLE stg.yellow_trip_reject;
    UPDATE meta.etl_load_control SET status=N'Purged', loaded_at=SYSDATETIME()
    WHERE period_key=@k AND dataset IN (N'yellow_trip',N'fact_trip');
COMMIT;
SELECT (SELECT COUNT_BIG(*) FROM stg.yellow_trip) AS stg_rows, (SELECT COUNT_BIG(*) FROM stg.yellow_trip_reject) AS reject_rows,
       (SELECT COUNT_BIG(*) FROM dds.fact_trip) AS fact_rows;
GO
