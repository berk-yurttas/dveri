"""Platform usage report: Odak (whole app), Akış and İVME usage by ASELSAN sector.

One source of truth for both deliveries:
- the live report, installed into the app by the SQL from `build_install_sql`
- the Excel snapshot from `build_workbook`

All numbers come from `analytics_events` (pageviews, active seconds per page)
and `users.login_count`. A user's sector is read from the department segments
stored on their analytics events (sector/directorate/management), using the
same department names as the İvme sector cards in
dtfrontend/src/app/[platform]/page.tsx.
"""

import json
import re
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.schemas.reports import VisualizationConfig
from app.services.report_export_service import _sql_jsonb, _sql_str, _sql_text_array

REPORT_NAME = "Platform Kullanım Raporu"

# (path code, display name). "odak" is the whole app, not a path segment.
PLATFORMS = [("odak", "Odak"), ("akis", "Akış"), ("ivme", "İVME")]
_PLATFORM_NAMES = dict(PLATFORMS)

# Abbreviation -> distinctive part of the PocketBase department name.
# AGS/MEOS/REHİS/SST/UGES/TZYGMY match the departmentPrefix values of the
# İvme sector cards; HBT has no card, so it is matched by keyword.
SECTOR_PATTERNS = [
    ("AGS", "Aviyonik ve Güdüm Sistemleri"),
    ("HBT", "Haberleşme"),
    ("MEOS", "Mikroelk. ve Elek. Opt. Sis."),
    ("REHİS", "Radar ve Elekt. Harp Sist."),
    ("SST", "Savunma Sistem Teknolojileri"),
    ("UGES", "Ulş.Güv.Enj.Otm."),
    ("TZYGMY", "Tedarik Zinciri Yönetimi"),
]
SECTOR_ORDER = [abbr for abbr, _ in SECTOR_PATTERNS] + ["Diğer", "Bilinmiyor"]

_IDENT_RE = re.compile(r"^[\w.@-]+$")


def _lit(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def sector_case_sql(expr: str) -> str:
    """CASE expression mapping a department string to a sector abbreviation."""
    whens = "\n".join(f"        WHEN {expr} ILIKE {_lit('%' + pattern + '%')} THEN {_lit(abbr)}"
                      for abbr, pattern in SECTOR_PATTERNS)
    return (
        "CASE\n"
        f"{whens}\n"
        f"        WHEN {expr} IS NULL OR {expr} = '' THEN 'Bilinmiyor'\n"
        "        ELSE 'Diğer'\n"
        "    END"
    )


def _sector_order_sql(col: str) -> str:
    return f"array_position(ARRAY[{', '.join(_lit(s) for s in SECTOR_ORDER)}]::text[], {col})"


def _path_filter(platform: str) -> str:
    if platform not in _PLATFORM_NAMES:
        raise ValueError(f"Unknown platform: {platform!r}")
    if platform == "odak":
        return "TRUE"
    return f"lower(split_part(e.path, '/', 2)) = {_lit(platform)}"


_DEPT = "concat_ws('_', sector, directorate, management)"

# Latest event per user that carries department info (else latest event).
_USER_SECTOR_CTE = f"""user_sector AS (
    SELECT DISTINCT ON (user_id)
        user_id, sector, directorate, management,
        {sector_case_sql(_DEPT)} AS sektor
    FROM analytics_events
    WHERE user_id IS NOT NULL
    ORDER BY user_id, (sector IS NULL AND directorate IS NULL AND management IS NULL), "timestamp" DESC
)"""

# Odak user = logged in at least once, or seen in analytics.
_ODAK_USERS_CTE = """odak_users AS (
    SELECT username AS user_id FROM users WHERE login_count >= 1
    UNION
    SELECT user_id FROM analytics_events WHERE user_id IS NOT NULL
)"""


def sector_table_sql(platform: str) -> str:
    """Per-sector usage table for one platform."""
    path_filter = _path_filter(platform)
    is_odak = platform == "odak"
    users_cte = _ODAK_USERS_CTE if is_odak else "odak_users AS (SELECT DISTINCT user_id FROM ev)"
    tracked_col = '    izlenen AS "İzlenen Kullanıcı",\n' if is_odak else ""
    return f"""WITH {_USER_SECTOR_CTE},
ev AS (
    SELECT e.user_id, e.session_id, e.event_type, e.duration
    FROM analytics_events e
    WHERE e.user_id IS NOT NULL AND {path_filter}
),
{users_cte},
agg AS (
    SELECT COALESCE(us.sektor, 'Bilinmiyor') AS sektor,
        COUNT(DISTINCT ou.user_id) AS kullanici,
        COUNT(DISTINCT ev.user_id) AS izlenen,
        COUNT(ev.user_id) FILTER (WHERE ev.event_type = 'pageview') AS sayfa,
        COUNT(DISTINCT ev.session_id) AS oturum,
        COALESCE(SUM(ev.duration) FILTER (WHERE ev.duration > 0), 0) AS sure
    FROM odak_users ou
    LEFT JOIN user_sector us ON us.user_id = ou.user_id
    LEFT JOIN ev ON ev.user_id = ou.user_id
    GROUP BY 1
)
SELECT sektor AS "Sektör",
    kullanici AS "Kullanıcı",
{tracked_col}    ROUND(100.0 * kullanici / NULLIF(SUM(kullanici) OVER (), 0), 1)::float8 AS "Kullanıcı Payı (%)",
    sayfa AS "Sayfa Görüntüleme",
    ROUND(sayfa::numeric / NULLIF(izlenen, 0), 1)::float8 AS "Ortalama Sayfa / Kullanıcı",
    oturum AS "Oturum",
    ROUND(sure / 3600.0, 1)::float8 AS "Toplam Süre (saat)",
    ROUND(sure / 60.0 / NULLIF(izlenen, 0), 1)::float8 AS "Ortalama Süre / Kullanıcı (dk)",
    ROUND(sure / 60.0 / NULLIF(oturum, 0), 1)::float8 AS "Ortalama Süre / Oturum (dk)"
FROM agg
ORDER BY {_sector_order_sql('sektor')}"""


def monthly_active_sql(platform: str) -> str:
    """Monthly active users and pageviews for one platform."""
    return f"""SELECT to_char(date_trunc('month', e."timestamp"), 'YYYY-MM') AS "Ay",
    COUNT(DISTINCT e.user_id) AS "Aktif Kullanıcı",
    COUNT(*) FILTER (WHERE e.event_type = 'pageview') AS "Sayfa Görüntüleme"
FROM analytics_events e
WHERE e.user_id IS NOT NULL AND {_path_filter(platform)}
GROUP BY 1
ORDER BY 1"""


def summary_sql() -> str:
    """One row per platform: users, pageviews and per-user averages."""
    parts = []
    for order, (code, name) in enumerate(PLATFORMS):
        users = ("(SELECT COUNT(*) FROM odak_users)" if code == "odak"
                 else "COUNT(DISTINCT e.user_id)")
        parts.append(f"""    SELECT {order} AS ord, {_lit(name)} AS platform, {users} AS kullanici,
        COUNT(DISTINCT e.user_id) AS izlenen,
        COUNT(*) FILTER (WHERE e.event_type = 'pageview') AS sayfa,
        COALESCE(SUM(e.duration) FILTER (WHERE e.duration > 0), 0) AS sure
    FROM analytics_events e
    WHERE e.user_id IS NOT NULL AND {_path_filter(code)}""")
    union = "\n    UNION ALL\n".join(parts)
    return f"""WITH {_ODAK_USERS_CTE},
p AS (
{union}
)
SELECT platform AS "Platform",
    kullanici AS "Kullanıcı",
    sayfa AS "Sayfa Görüntüleme",
    ROUND(sayfa::numeric / NULLIF(izlenen, 0), 1)::float8 AS "Ortalama Sayfa / Kullanıcı",
    ROUND(sure / 60.0 / NULLIF(izlenen, 0), 1)::float8 AS "Ortalama Süre / Kullanıcı (dk)"
FROM p
ORDER BY ord"""


def overlap_sql() -> str:
    """How many Odak users also use Akış and/or İVME."""
    return f"""WITH {_ODAK_USERS_CTE},
flags AS (
    SELECT ou.user_id,
        bool_or(lower(split_part(e.path, '/', 2)) = 'akis') AS akis,
        bool_or(lower(split_part(e.path, '/', 2)) = 'ivme') AS ivme
    FROM odak_users ou
    LEFT JOIN analytics_events e ON e.user_id = ou.user_id
    GROUP BY ou.user_id
)
SELECT CASE
        WHEN akis AND ivme THEN 'Odak + Akış + İVME'
        WHEN akis THEN 'Odak + Akış'
        WHEN ivme THEN 'Odak + İVME'
        ELSE 'Sadece Odak'
    END AS "Kullanım",
    COUNT(*) AS "Kullanıcı"
FROM flags
GROUP BY 1
ORDER BY 2 DESC, 1"""


def mapping_check_sql() -> str:
    """Raw department segments per mapped sector, to review the mapping."""
    return f"""WITH {_USER_SECTOR_CTE}
SELECT COALESCE(sector, '') AS "Ham Sektör",
    COALESCE(directorate, '') AS "Ham Direktörlük",
    COALESCE(management, '') AS "Ham Müdürlük",
    sektor AS "Eşlenen Sektör",
    COUNT(*) AS "Kullanıcı"
FROM user_sector
GROUP BY 1, 2, 3, 4
ORDER BY {_sector_order_sql('sektor')}, 5 DESC, 1, 2, 3"""


def _viz(type_: str, title: str, **fields: Any) -> dict[str, Any]:
    # Same shape the report editor saves (VisualizationConfig.dict(), snake_case).
    return json.loads(VisualizationConfig(type=type_, title=title, **fields).json())


def _query(name: str, sql: str, viz: dict[str, Any]) -> dict[str, Any]:
    return {"name": name, "sql": sql, "visualization": viz}


def report_definition() -> list[dict[str, Any]]:
    """Tabs and queries of the live report."""
    summary, overlap = summary_sql(), overlap_sql()
    tabs = [{
        "name": "Genel Bakış",
        "queries": [
            _query("Platform Özeti", summary, _viz("table", "Platform Özeti")),
            _query("Platform Kullanıcı Sayıları", summary,
                   _viz("bar", "Platform Kullanıcı Sayıları", xAxis="Platform", yAxis="Kullanıcı")),
            _query("Platform Kullanım Kombinasyonları", overlap,
                   _viz("pie", "Platform Kullanım Kombinasyonları", labelField="Kullanım", valueField="Kullanıcı")),
        ],
    }]
    for code, name in PLATFORMS:
        table, monthly = sector_table_sql(code), monthly_active_sql(code)
        tabs.append({
            "name": name,
            "queries": [
                _query(f"{name} - Sektör Bazlı Kullanım", table, _viz("table", f"{name} - Sektör Bazlı Kullanım")),
                _query(f"{name} - Sektöre Göre Kullanıcı", table,
                       _viz("bar", f"{name} - Sektöre Göre Kullanıcı", xAxis="Sektör", yAxis="Kullanıcı")),
                _query(f"{name} - Kullanıcı Dağılımı", table,
                       _viz("pie", f"{name} - Kullanıcı Dağılımı", labelField="Sektör", valueField="Kullanıcı")),
                _query(f"{name} - Ortalama Sayfa Görüntüleme", table,
                       _viz("bar", f"{name} - Ortalama Sayfa Görüntüleme / Kullanıcı",
                            xAxis="Sektör", yAxis="Ortalama Sayfa / Kullanıcı")),
                _query(f"{name} - Ortalama Süre", table,
                       _viz("bar", f"{name} - Ortalama Süre / Kullanıcı (dk)",
                            xAxis="Sektör", yAxis="Ortalama Süre / Kullanıcı (dk)")),
                _query(f"{name} - Aylık Aktif Kullanıcı", monthly,
                       _viz("line", f"{name} - Aylık Aktif Kullanıcı", xAxis="Ay", yAxis="Aktif Kullanıcı")),
            ],
        })
    return tabs


def build_install_sql(*, platform_code: str, owner_username: str, shared_users: list[str],
                      db_config: dict[str, Any]) -> str:
    """PL/pgSQL script that creates the live report in a dt_report database.

    `db_config` is stored on the report and must point at the database that
    holds analytics_events and users (the app's own PostgreSQL).
    """
    for value in [platform_code, owner_username, *shared_users]:
        if not _IDENT_RE.match(value or ""):
            raise ValueError(f"Invalid platform code or username: {value!r}")
    allowed = list(dict.fromkeys([owner_username, *shared_users]))

    lines = [
        "-- ============================================================",
        f"-- {REPORT_NAME} kurulum scripti",
        "-- Odak / Akis / IVME kullanimini sektor bazli gosteren raporu olusturur.",
        "-- UYARI: db_config veritabani sifresini icerir; dosyayi paylasmayin.",
        "-- ============================================================",
        "DO $USAGE_REPORT$",
        "DECLARE",
        "    v_platform_id INTEGER;",
        "    v_owner_id INTEGER;",
        "    v_report_id INTEGER;",
        "    v_tab_id INTEGER;",
        "BEGIN",
        f"    SELECT id INTO v_platform_id FROM platforms WHERE code = {_lit(platform_code)};",
        "    IF v_platform_id IS NULL THEN",
        f"        RAISE EXCEPTION 'Platform bulunamadi: {platform_code}';",
        "    END IF;",
        f"    SELECT id INTO v_owner_id FROM users WHERE username = {_lit(owner_username)};",
        "    IF v_owner_id IS NULL THEN",
        f"        RAISE EXCEPTION 'Kullanici bulunamadi: {owner_username}';",
        "    END IF;",
        "",
        "    INSERT INTO reports (",
        "        platform_id, name, description, owner_id, is_public, tags,",
        "        global_filters, layout_config, color, allowed_departments,",
        "        allowed_users, is_direct_link, db_config,",
        "        filter_by_department, filter_by_step_department, created_at, updated_at",
        "    ) VALUES (",
        f"        v_platform_id, {_sql_str(REPORT_NAME)},",
        f"        {_sql_str('Odak, Akış ve İVME kullanımının sektör bazlı dağılımı (tüm zamanlar).')},",
        "        v_owner_id, FALSE, ARRAY[]::text[],",
        "        '[]'::jsonb, '[]'::jsonb, '#3B82F6', ARRAY[]::text[],",
        f"        {_sql_text_array(allowed)}, FALSE, {_sql_jsonb(db_config)},",
        "        FALSE, FALSE, now(), now()",
        "    ) RETURNING id INTO v_report_id;",
    ]
    for tab_index, tab in enumerate(report_definition()):
        lines += [
            "",
            f"    -- Sekme: {tab['name']}",
            "    INSERT INTO report_tabs (report_id, name, order_index, layout_config, created_at, updated_at)",
            f"    VALUES (v_report_id, {_sql_str(tab['name'])}, {tab_index}, '[]'::jsonb, now(), now())",
            "    RETURNING id INTO v_tab_id;",
        ]
        for query_index, q in enumerate(tab["queries"]):
            lines += [
                "    INSERT INTO report_queries (report_id, tab_id, name, sql, visualization_config, order_index, created_at, updated_at)",
                f"    VALUES (v_report_id, v_tab_id, {_sql_str(q['name'])}, {_sql_str(q['sql'])},",
                f"        {_sql_jsonb(q['visualization'])}, {tab_index * 100 + query_index}, now(), now());",
            ]
    lines += [
        "",
        f"    RAISE NOTICE '{REPORT_NAME} olusturuldu, rapor id: %', v_report_id;",
        "END",
        "$USAGE_REPORT$;",
        "",
    ]
    return "\n".join(lines)


def collect_results(cursor) -> dict[str, tuple[list[str], list[tuple]]]:
    """Run every Excel query on a DB-API cursor; key results for build_workbook."""
    queries = {"summary": summary_sql(), "overlap": overlap_sql(), "mapping_check": mapping_check_sql()}
    for code, _ in PLATFORMS:
        queries[f"sector:{code}"] = sector_table_sql(code)
        queries[f"monthly:{code}"] = monthly_active_sql(code)
    results = {}
    for key, sql in queries.items():
        cursor.execute(sql)
        results[key] = ([d[0] for d in cursor.description], [tuple(r) for r in cursor.fetchall()])
    return results


# ---------------------------------------------------------------- Excel

_HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_TITLE_FONT = Font(bold=True, size=14)
_NOTE_FONT = Font(italic=True, color="666666")

DEFINITIONS = [
    ("Odak kullanıcısı", "Uygulamaya en az bir kez giriş yapmış (login_count ≥ 1) ya da kullanım kaydı olan kullanıcı."),
    ("Akış / İVME kullanıcısı", "/akis veya /ivme altındaki en az bir sayfayı açmış kullanıcı."),
    ("İzlenen kullanıcı", "Kullanım kaydı (sayfa görüntüleme) olan kullanıcı. Ortalamalar bu sayıya bölünür."),
    ("Sayfa görüntüleme", "Açılan sayfa sayısı."),
    ("Süre", "Sayfada aktif geçirilen süre (sekme arka plandayken sayılmaz)."),
    ("Oturum", "Tarayıcı sekmesi oturumu."),
    ("Sektör", "Kullanıcının departmanından eşlenir; eşleşmeyenler 'Diğer', departmanı olmayanlar 'Bilinmiyor'. Kontrol sayfasına bakın."),
    ("Dönem", "Tüm zamanlar."),
]


def _write_table(ws, top: int, left: int, columns: list[str], rows: list[tuple]) -> tuple[int, int]:
    """Write a header + rows; return (header_row, last_row)."""
    for j, col in enumerate(columns):
        cell = ws.cell(top, left + j, col)
        cell.fill, cell.font = _HEADER_FILL, _HEADER_FONT
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for i, row in enumerate(rows, start=1):
        for j, value in enumerate(row):
            ws.cell(top + i, left + j, value)
    for j, col in enumerate(columns):
        letter = get_column_letter(left + j)
        width = max([len(str(col))] + [len(str(r[j])) for r in rows if r[j] is not None]) + 2
        ws.column_dimensions[letter].width = max(ws.column_dimensions[letter].width or 0, min(width, 45))
    return top, top + len(rows)


def _col(columns: list[str], name: str) -> int:
    return columns.index(name) + 1


def _bar(ws, title: str, columns: list[str], header: int, last: int, y_name: str, anchor: str, color: str):
    chart = BarChart()
    chart.title, chart.style, chart.legend = title, 10, None
    chart.height, chart.width = 7.5, 15
    chart.add_data(Reference(ws, min_col=_col(columns, y_name), min_row=header, max_row=last), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=header + 1, max_row=last))
    chart.series[0].graphicalProperties.solidFill = color
    chart.dataLabels = DataLabelList()
    chart.dataLabels.showVal = True
    ws.add_chart(chart, anchor)


def _sheet_header(ws, title: str, note: str):
    ws["A1"] = title
    ws["A1"].font = _TITLE_FONT
    ws["A2"] = note
    ws["A2"].font = _NOTE_FONT


def build_workbook(results: dict[str, tuple[list[str], list[tuple]]], generated_at: str = "") -> Workbook:
    """Build the Excel report from query results keyed by:
    summary, overlap, mapping_check, sector:<code>, monthly:<code>."""
    wb = Workbook()
    note = f"Dönem: tüm zamanlar. Oluşturulma: {generated_at}".strip()

    ws = wb.active
    ws.title = "Genel Bakış"
    _sheet_header(ws, REPORT_NAME, note)
    cols, rows = results["summary"]
    header, last = _write_table(ws, 4, 1, cols, rows)
    _bar(ws, "Platform Kullanıcı Sayıları", cols, header, last, "Kullanıcı", "H4", "1F4E78")
    ocols, orows = results["overlap"]
    o_header, o_last = _write_table(ws, last + 3, 1, ocols, orows)
    pie = PieChart()
    pie.title, pie.height, pie.width = "Platform Kullanım Kombinasyonları", 7.5, 12
    pie.add_data(Reference(ws, min_col=2, min_row=o_header, max_row=o_last), titles_from_data=True)
    pie.set_categories(Reference(ws, min_col=1, min_row=o_header + 1, max_row=o_last))
    pie.dataLabels = DataLabelList()
    pie.dataLabels.showPercent = True
    ws.add_chart(pie, "H20")
    def_top = o_last + 3
    ws.cell(def_top, 1, "Tanımlar").font = Font(bold=True)
    for i, (term, text) in enumerate(DEFINITIONS, start=1):
        ws.cell(def_top + i, 1, term).font = Font(bold=True)
        ws.cell(def_top + i, 2, text)

    for code, name in PLATFORMS:
        ws = wb.create_sheet(name)
        _sheet_header(ws, f"{name} - Sektör Bazlı Kullanım", note)
        cols, rows = results[f"sector:{code}"]
        header, last = _write_table(ws, 4, 1, cols, rows)
        ws.freeze_panes = ws.cell(header + 1, 2)
        if rows:
            _bar(ws, f"{name} - Sektöre Göre Kullanıcı", cols, header, last, "Kullanıcı", f"A{last + 3}", "1F4E78")
            pie = PieChart()
            pie.title, pie.height, pie.width = f"{name} - Kullanıcı Dağılımı", 7.5, 12
            pie.add_data(Reference(ws, min_col=_col(cols, "Kullanıcı"), min_row=header, max_row=last),
                         titles_from_data=True)
            pie.set_categories(Reference(ws, min_col=1, min_row=header + 1, max_row=last))
            pie.dataLabels = DataLabelList()
            pie.dataLabels.showPercent = True
            ws.add_chart(pie, f"J{last + 3}")
            _bar(ws, "Ortalama Sayfa Görüntüleme / Kullanıcı", cols, header, last,
                 "Ortalama Sayfa / Kullanıcı", f"A{last + 19}", "2E8B57")
            _bar(ws, "Ortalama Süre / Kullanıcı (dk)", cols, header, last,
                 "Ortalama Süre / Kullanıcı (dk)", f"J{last + 19}", "C0504D")
        mcols, mrows = results[f"monthly:{code}"]
        m_left = len(cols) + 3
        ws.cell(header - 1, m_left, "Aylık Aktif Kullanıcı").font = Font(bold=True)
        m_header, m_last = _write_table(ws, header, m_left, mcols, mrows)
        if mrows:
            line = LineChart()
            line.title, line.height, line.width, line.legend = f"{name} - Aylık Aktif Kullanıcı", 7.5, 27, None
            line.add_data(Reference(ws, min_col=m_left + 1, min_row=m_header, max_row=m_last), titles_from_data=True)
            line.set_categories(Reference(ws, min_col=m_left, min_row=m_header + 1, max_row=m_last))
            ws.add_chart(line, f"A{last + 35}")

    ws = wb.create_sheet("Kontrol")
    _sheet_header(ws, "Sektör Eşleme Kontrolü",
                  "Her kullanıcının departman parçaları ve eşlendiği sektör. 'Diğer' satırlarını kontrol edin.")
    cols, rows = results["mapping_check"]
    _write_table(ws, 4, 1, cols, rows)
    ws.freeze_panes = "A5"
    return wb
