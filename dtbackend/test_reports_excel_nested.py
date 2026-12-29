"""Unit tests for expandable nested Excel flattening. No DB.

Run with: python -m unittest test_reports_excel_nested -v
"""
import unittest

from app.services.reports_service import (
    NESTED_EXPORT_CONCURRENCY,
    ReportsService,
    apply_expandable_placeholders,
    batch_union_sql,
    extract_expandable_nested_queries,
    flatten_nested_export,
    prefetch_nested_export,
    split_batch_result,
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
        # mssql: no batching, so this exercises the one-query-per-row path.
        columns, data = self._service()._expand_nested_export_table(
            ["id"], parents, nested, "mssql", {"host": "h"}, None,
        )
        self.assertLessEqual(self.peak, NESTED_EXPORT_CONCURRENCY)
        self.assertGreater(self.peak, 1)  # still parallel
        self.assertEqual(len(data), 30 * 5 * 5)
        self.assertEqual(columns, ["id", "k", "k (L2)"])


class BatchUnionSqlTest(unittest.TestCase):
    def test_wraps_each_query_with_key_and_strips_semicolon(self):
        sql = batch_union_sql(["SELECT a FROM t WHERE p = '1';", "SELECT a FROM t -- note"])
        self.assertEqual(
            sql,
            'SELECT 0 AS "__dt_batch_key", _b0.* FROM (\nSELECT a FROM t WHERE p = \'1\'\n) AS _b0\n'
            "UNION ALL\n"
            'SELECT 1 AS "__dt_batch_key", _b1.* FROM (\nSELECT a FROM t -- note\n) AS _b1',
        )

    def test_strips_semicolon_before_trailing_comment(self):
        sql = batch_union_sql(["SELECT a FROM t ORDER BY a; -- newest first\n  "])
        self.assertIn("\nSELECT a FROM t ORDER BY a -- newest first\n) AS _b0", sql)
        self.assertNotIn(";", sql)

    def test_split_groups_rows_by_key_in_order(self):
        parts = split_batch_result(
            ["__dt_batch_key", "a", "b"],
            [[1, "x", 1], [0, "y", 2], [1, "z", 3]],
            3,
        )
        self.assertEqual(parts, [
            (["a", "b"], [["y", 2]]),
            (["a", "b"], [["x", 1], ["z", 3]]),
            (["a", "b"], []),
        ])

    def test_split_accepts_key_formatted_as_text(self):
        parts = split_batch_result(["__dt_batch_key", "a"], [["0", "y"]], 1)
        self.assertEqual(parts, [(["a"], [["y"]])])


class PrefetchNestedExportTest(unittest.TestCase):
    def test_one_call_per_level_across_all_parents(self):
        nested = [{
            "sql": "child {{id}}",
            "expandableFields": ["id"],
            "nestedQueries": [{"sql": "leaf {{k}}", "expandableFields": ["k"]}],
        }]
        calls = []

        def fetch_many(sqls):
            calls.append(list(sqls))
            return {sql: (["k"], [[f"{sql}/a"], [f"{sql}/b"]]) for sql in sqls}

        prefetch_nested_export(["id"], [[1], [2], [1]], nested, fetch_many)
        self.assertEqual(calls[0], ["child '1'", "child '2'"])  # deduplicated
        self.assertEqual(len(calls), 2)
        self.assertEqual(sorted(calls[1]), sorted([  # placeholder values are quote-escaped
            "leaf 'child ''1''/a'", "leaf 'child ''1''/b'", "leaf 'child ''2''/a'", "leaf 'child ''2''/b'",
        ]))

    def test_skips_children_of_unfetched_queries(self):
        nested = [{
            "sql": "child {{id}}",
            "expandableFields": ["id"],
            "nestedQueries": [{"sql": "leaf {{k}}", "expandableFields": ["k"]}],
        }]
        calls = []

        def fetch_many(sqls):
            calls.append(list(sqls))
            return {}  # batch failed: per-row expansion will fetch these later

        prefetch_nested_export(["id"], [[1]], nested, fetch_many)
        self.assertEqual(calls, [["child '1'"]])


class BatchedNestedExportServiceTest(unittest.TestCase):
    def _service(self, fail_batches=False):
        service = object.__new__(ReportsService)
        self.executed = []
        children = {"1": [["a"], ["b"]], "2": [["c"]]}

        def fake_fetch(sql, db_type, db_config, platform):
            self.executed.append(sql)
            if "UNION ALL" in sql or sql.startswith('SELECT 0 AS "__dt_batch_key"'):
                if fail_batches:
                    raise RuntimeError("batch failed")
                rows = []
                for key, part in enumerate(sql.split("\nUNION ALL\n")):
                    parent = part.split("'")[1]
                    rows += [[key, *child] for child in children[parent]]
                return ["__dt_batch_key", "name"], rows
            return ["name"], children[sql.split("'")[1]]

        service._fetch_export_table = fake_fetch
        service.sanitize_sql_query = lambda sql: sql
        return service

    def _expand(self, service):
        nested = [{"sql": "SELECT name FROM c WHERE p = {{id}}", "expandableFields": ["id"]}]
        return service._expand_nested_export_table(["id"], [[1], [2]], nested, "postgresql", {"host": "h"}, None)

    def test_postgres_children_fetched_in_one_batch(self):
        columns, data = self._expand(self._service())
        self.assertEqual(columns, ["id", "name"])
        self.assertEqual(data, [[1, "a"], [1, "b"], [2, "c"]])
        self.assertEqual(len(self.executed), 1)

    def test_failed_batch_falls_back_to_per_row_queries(self):
        columns, data = self._expand(self._service(fail_batches=True))
        self.assertEqual(data, [[1, "a"], [1, "b"], [2, "c"]])
        self.assertEqual(len(self.executed), 3)  # 1 failed batch + 2 per-row


if __name__ == "__main__":
    unittest.main()
