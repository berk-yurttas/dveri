"""Unit tests for dropdown option paging without a COUNT query. No DB.

A report page opens every dropdown of every query; each used to run a COUNT over
the whole DISTINCT list plus the page itself. The page is now fetched with one
extra row, which tells whether there is more.

Run with: python -m unittest test_dropdown_paging -v
"""
import asyncio
import unittest

from app.services.reports_service import ReportsService, dropdown_page_query, dropdown_page_result


class DropdownPageQueryTest(unittest.TestCase):
    def test_fetches_one_row_more_than_the_page(self):
        self.assertEqual(dropdown_page_query("SELECT DISTINCT x FROM t", 1, 50),
                         "SELECT DISTINCT x FROM t LIMIT 51 OFFSET 0")

    def test_offset_follows_the_page(self):
        self.assertEqual(dropdown_page_query("SELECT DISTINCT x FROM t", 3, 20),
                         "SELECT DISTINCT x FROM t LIMIT 21 OFFSET 40")


class DropdownPageResultTest(unittest.TestCase):
    def test_extra_row_means_more_and_is_not_returned(self):
        rows = [(i, f"L{i}") for i in range(51)]
        out = dropdown_page_result(rows, page=1, page_size=50)
        self.assertEqual(len(out["options"]), 50)
        self.assertEqual(out["options"][0], {"value": 0, "label": "L0"})
        self.assertTrue(out["has_more"])
        # total is a lower bound while there is more: what is loaded plus the next one
        self.assertEqual(out["total"], 51)
        self.assertEqual((out["page"], out["page_size"]), (1, 50))

    def test_last_page_has_no_more_and_an_exact_total(self):
        rows = [("a",), ("b",)]
        out = dropdown_page_result(rows, page=2, page_size=50)
        self.assertEqual(out["options"], [{"value": "a", "label": "a"}, {"value": "b", "label": "b"}])
        self.assertFalse(out["has_more"])
        self.assertEqual(out["total"], 52)

    def test_empty_list(self):
        out = dropdown_page_result([], page=1, page_size=50)
        self.assertEqual((out["options"], out["has_more"], out["total"]), ([], False, 0))


class _Cursor:
    def __init__(self, log, rows):
        self.log, self.rows = log, rows

    def execute(self, sql):
        self.log.append(sql)

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return (len(self.rows),)

    def close(self):
        pass


class _Conn:
    def __init__(self, log, rows):
        self.log, self.rows = log, rows

    def cursor(self):
        return _Cursor(self.log, self.rows)


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    def get_connection(self, **_kw):
        return self.conn

    def return_connection(self, _conn, **_kw):
        pass


class RunDropdownQueryTest(unittest.TestCase):
    def test_postgres_runs_only_the_page_query(self):
        log: list[str] = []
        service = ReportsService(db=None)
        service._connection_pool = _Pool(_Conn(log, [("a",), ("b",), ("c",)]))
        out = asyncio.run(service.run_dropdown_query(
            "SELECT DISTINCT x FROM t", db_config={"db_type": "postgresql"}, page=1, page_size=2))
        self.assertEqual(len(log), 1)
        self.assertNotIn("COUNT", log[0].upper())
        self.assertTrue(log[0].endswith("LIMIT 3 OFFSET 0"))
        self.assertEqual([o["value"] for o in out["options"]], ["a", "b"])
        self.assertTrue(out["has_more"])


if __name__ == "__main__":
    unittest.main()
