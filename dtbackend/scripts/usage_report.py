"""Platform usage report (Odak / Akış / İVME by sector).

Excel snapshot (read-only connection to the app PostgreSQL from .env):
    python -m scripts.usage_report excel --out platform_kullanim.xlsx

Live report install script (does not connect; review, then run it with psql):
    python -m scripts.usage_report install-sql --out usage_report_install.sql \
        --platform <platform code> --owner <your username> --share user1,user2

The install script stores the app DB connection (incl. password) in the
report's db_config, like any other report. Do not share the .sql file.
"""

import argparse
from datetime import datetime

import psycopg2

from app.core.config import settings
from app.services import usage_report


def _db_config() -> dict:
    return {
        "db_type": "postgresql",
        "host": settings.POSTGRES_SERVER,
        "port": settings.POSTGRES_PORT,
        "database": settings.POSTGRES_DB,
        "user": settings.POSTGRES_USER,
        "password": settings.POSTGRES_PASSWORD,
    }


def export_excel(out: str) -> None:
    cfg = _db_config()
    conn = psycopg2.connect(host=cfg["host"], port=cfg["port"], dbname=cfg["database"],
                            user=cfg["user"], password=cfg["password"])
    try:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            results = usage_report.collect_results(cur)
    finally:
        conn.close()
    usage_report.build_workbook(results, generated_at=datetime.now().strftime("%d.%m.%Y %H:%M")).save(out)
    print(f"Excel yazıldı: {out}")


def write_install_sql(out: str, platform: str, owner: str, share: list[str]) -> None:
    sql = usage_report.build_install_sql(platform_code=platform, owner_username=owner,
                                         shared_users=share, db_config=_db_config())
    with open(out, "w", encoding="utf-8") as f:
        f.write(sql)
    print(f"Kurulum scripti yazıldı: {out}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    excel = sub.add_parser("excel", help="Excel raporu üret")
    excel.add_argument("--out", default="platform_kullanim.xlsx")
    install = sub.add_parser("install-sql", help="Canlı rapor kurulum SQL'i üret")
    install.add_argument("--out", default="usage_report_install.sql")
    install.add_argument("--platform", required=True, help="Raporun görüneceği platform kodu")
    install.add_argument("--owner", required=True, help="Rapor sahibi kullanıcı adı")
    install.add_argument("--share", default="", help="Virgülle ayrılmış, raporu görecek kullanıcılar")
    args = parser.parse_args()

    if args.command == "excel":
        export_excel(args.out)
    else:
        share = [u.strip() for u in args.share.split(",") if u.strip()]
        write_install_sql(args.out, args.platform, args.owner, share)


if __name__ == "__main__":
    main()
