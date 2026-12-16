"""Integration tests for the usage report SQL against a THROWAWAY PostgreSQL.

Skipped unless USAGE_REPORT_TEST_DSN is set, e.g.
    USAGE_REPORT_TEST_DSN=postgresql://postgres@localhost:55433/usage_report_test
Never point this at a real database: it drops and recreates all app tables.

Run with: python -m unittest test_usage_report_pg -v
"""
import os
import unittest

DSN = os.getenv("USAGE_REPORT_TEST_DSN")


@unittest.skipUnless(DSN, "USAGE_REPORT_TEST_DSN not set")
class UsageReportSqlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2
        from sqlalchemy import create_engine

        from app.core.database import PostgreSQLBase
        import app.models.postgres_models  # noqa: F401  (register tables)

        engine = create_engine(DSN.replace("postgresql://", "postgresql+psycopg2://"))
        PostgreSQLBase.metadata.drop_all(engine)
        PostgreSQLBase.metadata.create_all(engine)
        engine.dispose()

        cls.conn = psycopg2.connect(DSN)
        cls.conn.autocommit = True
        cur = cls.conn.cursor()
        cur.execute("""
            INSERT INTO users (username, name, login_count, can_view_work_orders) VALUES
              ('alice', 'Alice', 3, false), ('bob', 'Bob', 1, false), ('carol', 'Carol', 0, false),
              ('dave', 'Dave', 2, false), ('erin', 'Erin', 0, false);
            INSERT INTO platforms (code, name, display_name, db_type, is_active)
              VALUES ('odak', 'Odak', 'Odak', 'postgresql', true);
        """)
        rehis = ("Radar ve Elekt. Harp Sist. Sektör Bşk.", "D1", "M1")
        sst = ("Genel Müdürlük", "Savunma Sistem Teknolojileri Sektör Bşk.", "X")
        other = ("Başka GMY", "D9", "M9")
        events = [
            # user, type, path, session, duration, ts, (sector, directorate, management)
            ("alice", "pageview", "/x", "s0", 0, "2026-10-01", (None, None, None)),
            ("alice", "pageview", "/", "s1", 60, "2026-11-05", rehis),
            ("alice", "pageview", "/akis/reports/1", "s1", 120, "2026-11-05", rehis),
            ("alice", "page_leave", "/akis/reports/1", "s1", 30, "2026-11-05", rehis),
            ("alice", "pageview", "/ivme", "s1", 0, "2026-11-05", rehis),
            ("bob", "pageview", "/AKIS", "s2", 300, "2026-12-01", sst),
            ("carol", "pageview", "/", "s3", 0, "2026-12-02", other),
            (None, "pageview", "/akis", "s4", 999, "2026-12-02", rehis),
        ]
        for user, etype, path, sess, dur, ts, (sec, dire, mgmt) in events:
            cur.execute(
                "INSERT INTO analytics_events (timestamp, event_type, path, session_id, user_id, "
                "sector, directorate, management, duration) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (ts, etype, path, sess, user, sec, dire, mgmt, dur),
            )

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def _run(self, sql):
        cur = self.conn.cursor()
        cur.execute(sql)
        return [d[0] for d in cur.description], [tuple(r) for r in cur.fetchall()]

    def test_akis_sector_table(self):
        from app.services import usage_report as ur
        cols, rows = self._run(ur.sector_table_sql("akis"))
        by = {r[0]: dict(zip(cols, r)) for r in rows}
        self.assertEqual(list(by), ["REHİS", "SST"])
        self.assertEqual(by["REHİS"]["Kullanıcı"], 1)
        self.assertEqual(by["REHİS"]["Sayfa Görüntüleme"], 1)
        self.assertEqual(by["REHİS"]["Ortalama Süre / Kullanıcı (dk)"], 2.5)  # 120 + 30 s
        self.assertEqual(by["SST"]["Ortalama Süre / Kullanıcı (dk)"], 5.0)
        self.assertEqual(by["SST"]["Kullanıcı Payı (%)"], 50.0)

    def test_odak_counts_logins_and_tracked_users(self):
        from app.services import usage_report as ur
        cols, rows = self._run(ur.sector_table_sql("odak"))
        by = {r[0]: dict(zip(cols, r)) for r in rows}
        self.assertEqual(list(by), ["REHİS", "SST", "Diğer", "Bilinmiyor"])
        self.assertEqual(sum(v["Kullanıcı"] for v in by.values()), 4)  # alice, bob, carol, dave
        self.assertEqual(by["Bilinmiyor"]["İzlenen Kullanıcı"], 0)  # dave: login, no events
        self.assertEqual(by["REHİS"]["Sayfa Görüntüleme"], 4)
        self.assertEqual(by["REHİS"]["Ortalama Sayfa / Kullanıcı"], 4.0)

    def test_ivme_monthly(self):
        from app.services import usage_report as ur
        self.assertEqual(self._run(ur.monthly_active_sql("ivme"))[1], [("2026-11", 1, 1)])
        self.assertEqual(self._run(ur.monthly_active_sql("akis"))[1], [("2026-11", 1, 1), ("2026-12", 1, 1)])

    def test_summary_and_overlap(self):
        from app.services import usage_report as ur
        summary = {r[0]: r[1] for r in self._run(ur.summary_sql())[1]}
        self.assertEqual(summary, {"Odak": 4, "Akış": 2, "İVME": 1})
        overlap = dict(self._run(ur.overlap_sql())[1])
        self.assertEqual(overlap, {"Sadece Odak": 2, "Odak + Akış": 1, "Odak + Akış + İVME": 1})

    def test_mapping_check_lists_raw_segments(self):
        from app.services import usage_report as ur
        cols, rows = self._run(ur.mapping_check_sql())
        self.assertIn(("Başka GMY", "D9", "M9", "Diğer", 1), rows)
        self.assertIn(("Genel Müdürlük", "Savunma Sistem Teknolojileri Sektör Bşk.", "X", "SST", 1), rows)

    def test_every_report_query_runs(self):
        from app.services import usage_report as ur
        for tab in ur.report_definition():
            for q in tab["queries"]:
                self._run(q["sql"])

    def test_install_script_creates_report(self):
        from app.services import usage_report as ur
        sql = ur.build_install_sql(platform_code="odak", owner_username="alice", shared_users=["bob"],
                                   db_config={"db_type": "postgresql", "host": "h", "port": 5432,
                                              "database": "d", "user": "u", "password": "p"})
        self._run(sql + "\nSELECT 1")
        cols, rows = self._run(
            "SELECT r.name, r.allowed_users, count(DISTINCT t.id), count(q.id) FROM reports r "
            "JOIN report_tabs t ON t.report_id = r.id JOIN report_queries q ON q.tab_id = t.id "
            "GROUP BY r.name, r.allowed_users")
        total = sum(len(t["queries"]) for t in ur.report_definition())
        self.assertEqual(rows, [(ur.REPORT_NAME, ["alice", "bob"], 4, total)])

    def test_install_script_fails_for_unknown_owner(self):
        import psycopg2
        from app.services import usage_report as ur
        sql = ur.build_install_sql(platform_code="odak", owner_username="nobody", shared_users=[],
                                   db_config={"db_type": "postgresql"})
        with self.assertRaises(psycopg2.Error):
            self._run(sql + "\nSELECT 1")


if __name__ == "__main__":
    unittest.main()
