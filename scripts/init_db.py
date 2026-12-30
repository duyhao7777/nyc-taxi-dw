"""Khoi tao database, schema va toan bo bang NYCTaxi_DW theo dung thu tu.

Dung trong container mage-taxi:
    docker exec mage-taxi python /home/src/scripts/init_db.py
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SQL_FILES = [
    "sql/00_setup/00_create_database.sql",
    "sql/04_metadata/04_metadata_tables.sql",
    "sql/02_staging/02_stg_taxi_zone.sql",
    "sql/02_staging/02_stg_yellow_trip.sql",
    "sql/03_dds/03_dds_tables.sql",
]


def main():
    runner = ROOT / "scripts" / "run_sql_file.py"
    for rel in SQL_FILES:
        sql_path = ROOT / rel
        if not sql_path.is_file():
            print(f"[FAIL] Khong tim thay file SQL: {sql_path}")
            sys.exit(1)
        print(f"\n=== Chay: {rel} ===")
        res = subprocess.run([sys.executable, str(runner), str(sql_path)], check=False)
        if res.returncode != 0:
            sys.exit(res.returncode)

    print("\n=== Kiem tra ket noi bang etl_common.py ===")
    res = subprocess.run([sys.executable, str(ROOT / "mage_etl" / "utils" / "etl_common.py")], check=False)
    sys.exit(res.returncode)


if __name__ == "__main__":
    main()
