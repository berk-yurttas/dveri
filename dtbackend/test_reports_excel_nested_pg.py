"""Integration test: batched nested Excel export against a THROWAWAY PostgreSQL.

Skipped unless EXPORT_TEST_DSN is set, e.g.
    EXPORT_TEST_DSN=postgresql://postgres@localhost:55434/export_bench
Creates and drops its own nx_* tables only. Never point this at a real database.

Run with: python -m unittest test_reports_excel_nested_pg -v
"""
import os
import unittest
from urllib.parse import urlparse

DSN = os.getenv("EXPORT_TEST_DSN")


@unittest.skipUnless(DSN, "EXPORT_TEST_DSN not set")
class BatchedNestedExportPgTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2

        url = urlparse(DSN)
        cls.db_config = {"db_type": "postgresql", "host": url.hostname, "port": url.port or 5432,
                         "database": url.path.lstrip("/"), "user": url.username or "postgres",
                         "password": url.password or ""}
        conn = psycopg2.connect(DSN)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("""
                DROP TABLE IF EXISTS nx_parent, nx_child, nx_leaf;
                CREATE TABLE nx_parent AS SELECT g AS id, 'P' || g AS name FROM generate_series(1, 450) g;
                CREATE TABLE nx_child AS
                    SELECT p.id * 10 + c AS child_id, p.id AS parent_id, 'C' || c AS label, c * 1.5 AS qty
                    FROM nx_parent p, generate_series(1, (p.id % 4)) c;   -- 0..3 children
                CREATE TABLE nx_leaf AS
                    SELECT ch.child_id, 'L' || l AS detail, DATE '2026-01-01' + l AS day
                    FROM nx_child ch, generate_series(1, 3) l;
            """)
        conn.close()

    @classmethod
    def tearDownClass(cls):
        import psycopg2
        conn = psycopg2.connect(DSN)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS nx_parent, nx_child, nx_leaf")
        conn.close()

    NESTED = [{
        "sql": "WITH c AS (SELECT * FROM nx_child WHERE parent_id = {{id}}) "
               "SELECT child_id, label, qty FROM c ORDER BY child_id DESC; -- newest first",
        "expandableFields": ["id"],
        "nestedQueries": [{
            "sql": "SELECT detail, day FROM nx_leaf WHERE child_id = {{child_id}} ORDER BY day",
            "expandableFields": ["child_id"],
        }],
    }]

    def _service(self):
        from app.services.reports_service import ReportsService
        service = object.__new__(ReportsService)
        self.executed = 0
        original = service._fetch_export_table

        def counting(sql, *args):
            self.executed += 1
            return original(sql, *args)

        service._fetch_export_table = counting
        return service

    def test_batched_export_matches_per_row_export(self):
        from app.services.reports_service import flatten_nested_export

        service = self._service()
        parent_columns, parents = service._fetch_export_table(
            "SELECT id, name FROM nx_parent ORDER BY id", "postgresql", self.db_config, None)

        def per_row_fetch(sql):
            return service._fetch_export_table(service.sanitize_sql_query(sql), "postgresql", self.db_config, None)

        self.executed = 0
        expected = flatten_nested_export(parent_columns, parents, self.NESTED, per_row_fetch, concurrency=4)
        per_row_queries = self.executed

        self.executed = 0
        actual = service._expand_nested_export_table(
            parent_columns, parents, self.NESTED, "postgresql", self.db_config, None)

        self.assertEqual(actual, expected)
        self.assertGreater(len(actual[1]), 1000)
        self.assertLess(self.executed, per_row_queries / 20)


if __name__ == "__main__":
    unittest.main()
