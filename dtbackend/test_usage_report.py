"""Unit tests for the platform usage report (SQL text, report definition,
install script, Excel workbook). No DB.

Run with: python -m unittest test_usage_report -v
"""
import io
import json
import re
import unittest
from pathlib import Path

from openpyxl import load_workbook

from app.schemas.reports import VisualizationConfig
from app.services import usage_report as ur


APP_SECTOR_PAGE = Path(__file__).resolve().parent.parent / "dtfrontend" / "src" / "app" / "[platform]" / "page.tsx"


class SectorMappingTest(unittest.TestCase):
    def test_every_app_sector_has_a_pattern_and_order(self):
        abbrs = [abbr for abbr, _ in ur.SECTOR_PATTERNS]
        self.assertEqual(abbrs, ["AGS", "HBT", "MEOS", "REHİS", "SST", "UGES", "TZYGMY"])
        self.assertEqual(ur.SECTOR_ORDER, abbrs + ["Diğer", "Bilinmiyor"])

    def test_patterns_match_department_prefixes_used_in_app(self):
        source = APP_SECTOR_PAGE.read_text(encoding="utf-8")
        prefixes = dict(re.findall(r"id: '(\w+)',.*?departmentPrefix: '([^']+)'", source, flags=re.S))
        patterns = dict(ur.SECTOR_PATTERNS)
        for app_id, abbr in [("rehis", "REHİS"), ("sst", "SST"), ("ags", "AGS"),
                             ("meos", "MEOS"), ("uges", "UGES"), ("tzygmy", "TZYGMY")]:
            self.assertIn(patterns[abbr], prefixes[app_id], abbr)

    def test_case_expression_lists_patterns_then_fallbacks(self):
        sql = ur.sector_case_sql("d")
        self.assertIn("WHEN d ILIKE '%Radar ve Elekt. Harp Sist.%' THEN 'REHİS'", sql)
        self.assertIn("THEN 'Bilinmiyor'", sql)
        self.assertIn("ELSE 'Diğer'", sql)


class PlatformSqlTest(unittest.TestCase):
    def test_akis_and_ivme_filter_by_first_path_segment(self):
        self.assertIn("lower(split_part(e.path, '/', 2)) = 'akis'", ur.sector_table_sql("akis"))
        self.assertIn("lower(split_part(e.path, '/', 2)) = 'ivme'", ur.sector_table_sql("ivme"))
        self.assertIn("lower(split_part(e.path, '/', 2)) = 'ivme'", ur.monthly_active_sql("ivme"))

    def test_odak_counts_logged_in_users_without_path_filter(self):
        sql = ur.sector_table_sql("odak")
        self.assertNotIn("split_part(e.path", sql)
        self.assertIn("login_count >= 1", sql)
        self.assertIn('"İzlenen Kullanıcı"', sql)
        self.assertNotIn('"İzlenen Kullanıcı"', ur.sector_table_sql("akis"))

    def test_unknown_platform_rejected(self):
        with self.assertRaises(ValueError):
            ur.sector_table_sql("x'; DROP TABLE users; --")


class ReportDefinitionTest(unittest.TestCase):
    def setUp(self):
        self.tabs = ur.report_definition()

    def test_tabs(self):
        self.assertEqual([t["name"] for t in self.tabs], ["Genel Bakış", "Odak", "Akış", "İVME"])

    def test_platform_tabs_have_table_bar_pie_line(self):
        for tab in self.tabs[1:]:
            types = [q["visualization"]["type"] for q in tab["queries"]]
            self.assertEqual(types.count("table"), 1, tab["name"])
            self.assertGreaterEqual(types.count("bar"), 2, tab["name"])
            self.assertEqual(types.count("pie"), 1, tab["name"])
            self.assertEqual(types.count("line"), 1, tab["name"])

    def test_visualizations_validate_and_use_safe_field_names(self):
        # Chart libraries treat '.' and '[' in a data key as a nested path.
        for tab in self.tabs:
            for q in tab["queries"]:
                VisualizationConfig(**q["visualization"])
                v = q["visualization"]
                for key in ("x_axis", "y_axis", "label_field", "value_field"):
                    if v.get(key):
                        self.assertNotRegex(v[key], r"[.\[\]]", f"{q['name']}:{key}")
                        self.assertIn(f'"{v[key]}"', q["sql"], f"{q['name']}:{key}")


class InstallSqlTest(unittest.TestCase):
    def setUp(self):
        self.db_config = {"db_type": "postgresql", "host": "h", "port": 5432,
                          "database": "dt_report", "user": "u", "password": "p'w"}
        self.sql = ur.build_install_sql(
            platform_code="odak", owner_username="b.yurttas",
            shared_users=["mgr1", "mgr2"], db_config=self.db_config,
        )

    def test_inserts_report_tabs_and_queries(self):
        tabs = ur.report_definition()
        self.assertEqual(self.sql.count("INSERT INTO reports ("), 1)
        self.assertEqual(self.sql.count("INSERT INTO report_tabs"), len(tabs))
        self.assertEqual(self.sql.count("INSERT INTO report_queries"), sum(len(t["queries"]) for t in tabs))

    def test_resolves_owner_and_platform_and_fails_loudly(self):
        self.assertIn("SELECT id INTO v_platform_id FROM platforms WHERE code = 'odak'", self.sql)
        self.assertIn("SELECT id INTO v_owner_id FROM users WHERE username = 'b.yurttas'", self.sql)
        self.assertEqual(self.sql.count("RAISE EXCEPTION"), 2)

    def test_shares_with_owner_and_users_and_escapes_quotes(self):
        self.assertIn("ARRAY['b.yurttas', 'mgr1', 'mgr2']::text[]", self.sql)
        self.assertIn("p''w", self.sql)

    def test_rejects_quote_in_identifiers(self):
        with self.assertRaises(ValueError):
            ur.build_install_sql(platform_code="o'dak", owner_username="u", shared_users=[], db_config=self.db_config)


class CollectResultsTest(unittest.TestCase):
    def test_runs_every_query_and_keys_results(self):
        class FakeCursor:
            def __init__(self):
                self.executed = []
                self.description = [("Sektör",), ("Kullanıcı",)]

            def execute(self, sql):
                self.executed.append(sql)

            def fetchall(self):
                return [("AGS", 1)]

        cur = FakeCursor()
        results = ur.collect_results(cur)
        expected = {"summary", "overlap", "mapping_check"} | {
            f"{kind}:{code}" for kind in ("sector", "monthly") for code, _ in ur.PLATFORMS}
        self.assertEqual(set(results), expected)
        self.assertEqual(len(cur.executed), len(expected))
        self.assertIn(ur.sector_table_sql("ivme"), cur.executed)
        self.assertEqual(results["summary"], (["Sektör", "Kullanıcı"], [("AGS", 1)]))


class WorkbookTest(unittest.TestCase):
    def _results(self):
        sector_cols = ["Sektör", "Kullanıcı", "Kullanıcı Payı (%)", "Sayfa Görüntüleme",
                       "Ortalama Sayfa / Kullanıcı", "Oturum", "Toplam Süre (saat)",
                       "Ortalama Süre / Kullanıcı (dk)", "Ortalama Süre / Oturum (dk)"]
        rows = [("AGS", 3, 60.0, 30, 10.0, 6, 1.5, 30.0, 15.0), ("HBT", 2, 40.0, 4, 2.0, 2, 0.1, 3.0, 3.0)]
        res = {"summary": (["Platform", "Kullanıcı"], [("Odak", 5), ("Akış", 2), ("İVME", 1)]),
               "overlap": (["Kullanım", "Kullanıcı"], [("Sadece Odak", 3)]),
               "mapping_check": (["Ham Sektör", "Ham Direktörlük", "Ham Müdürlük", "Eşlenen Sektör", "Kullanıcı"],
                                 [("X", "Y", "Z", "Diğer", 1)])}
        for code, _ in ur.PLATFORMS:
            res[f"sector:{code}"] = (sector_cols, rows)
            res[f"monthly:{code}"] = (["Ay", "Aktif Kullanıcı"], [("2026-11", 4), ("2026-12", 5)])
        return res

    def test_sheets_tables_and_charts(self):
        buf = io.BytesIO()
        ur.build_workbook(self._results()).save(buf)
        wb = load_workbook(io.BytesIO(buf.getvalue()))
        self.assertEqual(wb.sheetnames, ["Genel Bakış", "Odak", "Akış", "İVME", "Kontrol"])
        ws = wb["Akış"]
        header_row = next(r for r in range(1, 10) if ws.cell(r, 1).value == "Sektör")
        self.assertEqual([c.value for c in ws[header_row][:3]], ["Sektör", "Kullanıcı", "Kullanıcı Payı (%)"])
        self.assertEqual(ws.cell(header_row + 1, 1).value, "AGS")
        self.assertEqual(ws.cell(header_row + 2, 2).value, 2)

    def test_chart_counts(self):
        wb = ur.build_workbook(self._results())
        for name in ("Odak", "Akış", "İVME"):
            kinds = sorted(type(c).__name__ for c in wb[name]._charts)
            self.assertEqual(kinds, ["BarChart", "BarChart", "BarChart", "LineChart", "PieChart"], name)
        self.assertEqual(len(wb["Genel Bakış"]._charts), 2)


if __name__ == "__main__":
    unittest.main()
