"""Unit tests for expandable nested Excel flattening. No DB.

Run with: python -m unittest test_reports_excel_nested -v
"""
import unittest

from app.services.reports_service import (
    NESTED_EXPORT_CONCURRENCY,
    ReportsService,
    apply_expandable_placeholders,
    extract_expandable_nested_queries,
    flatten_nested_export,
)


class ExtractNestedQueriesTest(unittest.TestCase):
    def test_reads_camel_case_chart_options(self):
        viz = {
            "type": "expandable",
            "chartOptions": {
                "nestedQueries": [{"sql": "SELECT 1", "expandableFields": ["id"]}],
            },
        }
        nested = extract_expandable_nested_queries(viz)
        self.assertEqual(len(nested), 1)
        self.assertEqual(nested[0]["sql"], "SELECT 1")

    def test_reads_snake_case_chart_options(self):
        viz = {
            "type": "expandable",
            "chart_options": {
                "nested_queries": [{"sql": "SELECT 1", "expandable_fields": ["id"]}],
            },
        }
        nested = extract_expandable_nested_queries(viz)
        self.assertEqual(len(nested), 1)

    def test_ignores_non_expandable_visualizations(self):
        viz = {
            "type": "bar",
            "chartOptions": {
                "nestedQueries": [{"sql": "SELECT 1"}],
            },
        }
        self.assertEqual(extract_expandable_nested_queries(viz), [])


class PlaceholderTest(unittest.TestCase):
    def test_replaces_parent_field(self):
        sql = "SELECT * FROM child WHERE parent_id = {{id}}"
        result = apply_expandable_placeholders(sql, ["id"], ["id", "name"], [7, "Ada"])
        self.assertEqual(result, "SELECT * FROM child WHERE parent_id = '7'")

    def test_escapes_quotes(self):
        sql = "SELECT * FROM child WHERE name = {{name}}"
        result = apply_expandable_placeholders(sql, ["name"], ["name"], ["O'Brien"])
        self.assertEqual(result, "SELECT * FROM child WHERE name = 'O''Brien'")


class FlattenNestedExportTest(unittest.TestCase):
    def test_repeats_parent_for_each_child(self):
        nested = [{
            "sql": "SELECT * FROM child WHERE parent_id = {{id}}",
            "expandableFields": ["id"],
        }]
        fetched = {
            "SELECT * FROM child WHERE parent_id = '1'": (["child_name"], [["a"], ["b"]]),
            "SELECT * FROM child WHERE parent_id = '2'": (["child_name"], [["c"]]),
        }

        def fetch_sql(sql: str):
            return fetched.get(sql, ([], []))

        columns, data = flatten_nested_export(
            ["id", "name"],
            [[1, "Ada"], [2, "Grace"]],
            nested,
            fetch_sql,
            concurrency=1,
        )
        self.assertEqual(columns, ["id", "name", "child_name"])
        self.assertEqual(data, [
            [1, "Ada", "a"],
            [1, "Ada", "b"],
            [2, "Grace", "c"],
        ])

    def test_keeps_parent_when_child_is_empty(self):
        nested = [{
            "sql": "SELECT * FROM child WHERE parent_id = {{id}}",
            "expandableFields": ["id"],
        }]

        def fetch_sql(_sql: str):
            return ["child_name"], []

        columns, data = flatten_nested_export(
            ["id"],
            [[1]],
            nested,
            fetch_sql,
            concurrency=1,
        )
        self.assertEqual(columns, ["id", "child_name"])
        self.assertEqual(data, [[1, ""]])

    def test_renames_overlapping_child_columns(self):
        nested = [{
            "sql": "SELECT * FROM child WHERE parent_id = {{id}}",
            "expandableFields": ["id"],
        }]

        def fetch_sql(_sql: str):
            return ["id", "extra"], [[9, "x"]]

        columns, data = flatten_nested_export(
            ["id"],
            [[1]],
            nested,
            fetch_sql,
            concurrency=1,
        )
        self.assertEqual(columns, ["id", "id (L1)", "extra"])
        self.assertEqual(data, [[1, 9, "x"]])

    def test_flattens_second_level(self):
        nested = [{
            "sql": "SELECT * FROM child WHERE parent_id = {{id}}",
            "expandableFields": ["id"],
            "nestedQueries": [{
                "sql": "SELECT * FROM grandchild WHERE child_id = {{child_id}}",
                "expandableFields": ["child_id"],
            }],
        }]
        fetched = {
            "SELECT * FROM child WHERE parent_id = '1'": (["child_id"], [[10]]),
            "SELECT * FROM grandchild WHERE child_id = '10'": (["detail"], [["leaf"]]),
        }

        def fetch_sql(sql: str):
            return fetched.get(sql, ([], []))

        columns, data = flatten_nested_export(
            ["id"],
            [[1]],
            nested,
            fetch_sql,
            concurrency=1,
        )
        self.assertEqual(columns, ["id", "child_id", "detail"])
        self.assertEqual(data, [[1, 10, "leaf"]])


class NestedExportConnectionLimitTest(unittest.TestCase):
    """Nested export must never run more than NESTED_EXPORT_CONCURRENCY queries at
    once, whatever the depth: each running query holds a pool connection (max 20)."""

    def _service(self):
        import threading
        import time

        service = object.__new__(ReportsService)
        lock = threading.Lock()
        self.in_flight = 0
        self.peak = 0

        def fake_fetch(sql, db_type, db_config, platform):
            with lock:
                self.in_flight += 1
                self.peak = max(self.peak, self.in_flight)
            time.sleep(0.02)
            with lock:
                self.in_flight -= 1
            return ["k"], [[f"{sql}|{i}"] for i in range(5)]

        service._fetch_export_table = fake_fetch
        service.sanitize_sql_query = lambda sql: sql
        return service

    def test_two_levels_stay_within_limit_and_keep_all_rows(self):
        nested = [{
            "sql": "child {{id}}",
            "expandableFields": ["id"],
            "nestedQueries": [{"sql": "grandchild {{k}}", "expandableFields": ["k"]}],
        }]
        parents = [[i] for i in range(30)]
        columns, data = self._service()._expand_nested_export_table(
            ["id"], parents, nested, "postgresql", {"host": "h"}, None,
        )
        self.assertLessEqual(self.peak, NESTED_EXPORT_CONCURRENCY)
        self.assertGreater(self.peak, 1)  # still parallel
        self.assertEqual(len(data), 30 * 5 * 5)
        self.assertEqual(columns, ["id", "k", "k (L2)"])


if __name__ == "__main__":
    unittest.main()
