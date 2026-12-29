// Report Preview Types
export interface ReportPreviewRequest {
  sql_query: string
  limit?: number
  db_config?: Record<string, any> | null
}

export interface ReportPreviewResponse {
  columns: string[]
  data: any[][]
  total_rows: number
  execution_time_ms: number
  success: boolean
  message?: string
}

// SQL Validation Types
export interface SqlValidationRequest {
  query: string
}

export interface SqlValidationResponse {
  success: boolean
  message: string
  execution_time_ms: number
  explain_plan?: any[]
}

// Sample Queries Types
export interface SampleQuery {
  name: string
  description: string
  query: string
}

export interface SampleQueriesResponse {
  samples: SampleQuery[]
}

// Nested Query Configuration for Expandable Tables and Clickable Charts
export interface NestedQueryConfig {
  id: string
  sql: string
  expandableFields: string[]
  filters?: FilterConfig[]  // Filters for this nested query
  nestedQueries?: NestedQueryConfig[]  // Recursive for multiple levels
  // Visualization options for nested query (used in clickable charts)
  visualizationType?: 'table' | 'bar' | 'line' | 'pie' | 'area'
  xAxis?: string
  yAxis?: string
  labelField?: string
  valueField?: string
  lineYAxis?: string
  showLineOverlay?: boolean
  // Expandable tables: clicking a row produced by THIS nested query opens the
  // "Operasyon, CMM ve Test İzleri" panel, parametrized by the clicked child row.
  tracePanel?: TracePanelConfig
}

// Row detail card (table / expandable table top-level rows). Clicking a row injects
// the row's paramFields into {{placeholders}} of `sql`; the selected columns of the
// first result row are shown as the card's fields.
export interface RowDetailCardConfig {
  enabled: boolean
  title?: string  // default: 'Seçili Satır Detay Kartı'
  sql: string
  paramFields: string[]
}

// One "Doküman Linkleri" entry. `url` is a template: {{column}} is replaced with the
// URL-encoded value of that column in the clicked child row. Not a query.
export interface TraceDocumentLink {
  id: string
  title: string      // card heading, e.g. 'CMM Raporu'
  linkText?: string  // link text, e.g. 'PDF çıktısını aç' (defaults to 'Aç')
  url: string
}

// "Operasyon, CMM ve Test İzleri" panel for expandable-table child rows.
export interface TracePanelConfig {
  enabled: boolean
  title?: string           // default: 'Operasyon, CMM ve Test İzleri'
  paramFields: string[]    // child-row columns injected into {{placeholders}} of both queries
  operationSql?: string    // Operasyon Akışı: one step per row (col1 = title, col2 = subtitle)
  durationSql?: string     // Süre Dağılımı: [value, total] | [label, value, total] | [percent]
  links?: TraceDocumentLink[]  // Doküman Linkleri
  // Optional table card shown under the panel, rendered like a table visualization
  // (sorting, paging, colour rules) over the query's rows (max 1000).
  tableTitle?: string      // default: 'Detay Tablosu'
  tableSql?: string
  tableRowColorRules?: RowColorRule[]
  tableColumnValueColorRules?: ColumnValueColorRule[]
}

// Row Coloring Configuration for Table/Expandable Table
export interface RowColorRule {
  id: string
  columnName: string
  operator: '>' | '<' | '>=' | '<=' | '=' | '!='
  value: string | number
  color: string
}

// Column Value Coloring Configuration for Table/Expandable Table
export interface ColumnValueColorRule {
  id: string
  columnName: string
  value: string | number  // If empty, colors entire column
  color: string
  matchType?: 'exact' | 'contains'  // How to match the value
}

// Visualization Configuration Types
export interface VisualizationConfig {
  type: 'table' | 'expandable' | 'bar' | 'line' | 'pie' | 'area' | 'scatter' | 'pareto' | 'boxplot' | 'histogram' | 'card'
  xAxis?: string
  yAxis?: string
  labelField?: string
  valueField?: string
  groupBy?: string
  title?: string
  showLegend?: boolean
  colors?: string[]
  chartOptions?: {
    // Bar/Line/Area specific
    stacked?: boolean
    showGrid?: boolean
    showDataLabels?: boolean
    lineYAxis?: string
    showLineOverlay?: boolean
    legendFields?: string[]  // Fields to show as separate series in bar charts
    useLegendFieldValues?: boolean  // If true, show field values in legend instead of field names

    // Pie specific
    showPercentage?: boolean
    innerRadius?: number

    // Line specific
    smooth?: boolean
    showDots?: boolean

    // Scatter specific
    sizeField?: string

    // Histogram specific
    binCount?: number

    // Expandable table specific & Clickable chart specific
    nestedQueries?: NestedQueryConfig[]
    // For expandable tables: multiple queries in the list for multi-level expansion
    // For clickable charts: first query in the list is triggered on click

    // Clickable chart specific (enables click-to-drill-down)
    clickable?: boolean
    // When clickable=true, the first query in nestedQueries is executed on click

    // Tooltip configuration
    tooltipFields?: string[]
    fieldDisplayNames?: Record<string, string>

    // Card specific
    backgroundColor?: string

    // Table/Expandable table specific - Row coloring rules
    rowColorRules?: RowColorRule[]

    // Table/Expandable table specific - Column value coloring rules
    columnValueColorRules?: ColumnValueColorRule[]

    // Table/Expandable table specific - detail card opened on row click
    detailCard?: RowDetailCardConfig

    // Reference line for bar and line charts
    referenceLineField?: string
    referenceLineLabel?: string
    referenceLineColor?: string
  }
}

// Report Configuration Types (matching the frontend component)
export interface FilterConfig {
  id: string
  fieldName: string
  displayName: string
  type: 'date' | 'dropdown' | 'multiselect' | 'number' | 'text'
  dropdownQuery?: string
  required: boolean
  sqlExpression?: string  // Custom SQL expression to use instead of fieldName (e.g., "DATE(created_at)", "LOWER(email)")
  dependsOn?: string | null  // Field name of the filter this filter depends on (for cascading dropdowns)
}

export interface QueryConfig {
  id: string
  name: string
  sql: string
  visualization: VisualizationConfig
  filters: FilterConfig[]
  tabId?: string | null  // Optional: ID of the tab this query belongs to
}

export interface TabConfig {
  id: string
  name: string
  orderIndex: number
  layoutConfig?: any[]  // Grid layout configuration for queries in this tab
  queries: QueryConfig[]
}

export interface DatabaseConfig {
  name: string
  db_type: string
  host: string
  port: number
  database: string
  user: string
  password: string
  driver?: string
  connection_string?: string
}

export interface ReportConfig {
  name: string
  description: string
  tags: string[]
  queries: QueryConfig[]
  tabs?: TabConfig[]  // Optional: tabs with queries
  globalFilters?: FilterConfig[]  // Filters that apply to all queries in the report
  color?: string  // Color for report card border/theme
  is_public?: boolean
  allowedDepartments?: string[]
  allowedUsers?: string[]
  isDirectLink?: boolean  // If true, report uses direct link instead of queries
  directLink?: string  // Direct link URL to external report page
  dbConfig?: DatabaseConfig  // Database configuration for this report (selected from platform's db_configs)
  filterByDepartment?: boolean  // If true, automatically filter query results by user's department
  departmentFilterLevel?: string | null  // Department hierarchy level: 'sektor', 'direktorluk', 'mudurluk', 'birim', or null (full hierarchy)
  filterByStepDepartment?: boolean  // If true, filter by step_department column instead of department
}

// Future report save/load types
export interface SaveReportRequest {
  report: ReportConfig
}

export interface SavedReport extends ReportConfig {
  id: number
  owner_name: string
  created_at: string
  updated_at: string
  odak_last_run_at?: string | null
  created_by: string
  is_public: boolean
  layoutConfig?: any[]  // Grid layout configuration
  color?: string  // Color for report card border/theme
  allowedDepartments?: string[]
  allowedUsers?: string[]
  dbConfig?: DatabaseConfig  // Database configuration for this report
  filterByDepartment?: boolean  // If true, automatically filter query results by user's department
  departmentFilterLevel?: string | null  // Department hierarchy level
  filterByStepDepartment?: boolean  // If true, filter by step_department column instead of department
}

// Report execution types
export interface FilterValue {
  field_name: string
  value: any
  operator?: string
}

export interface ReportExecutionRequest {
  report_id: number
  query_id?: number
  filters?: FilterValue[]
  limit?: number
}

export interface QueryExecutionResult {
  query_id: number
  query_name: string
  columns: string[]
  data: any[][]
  total_rows: number
  execution_time_ms: number
  success: boolean
  message?: string
}

export interface ReportExecutionResponse {
  report_id: number
  report_name: string
  results: QueryExecutionResult[]
  total_execution_time_ms: number
  success: boolean
  message?: string
}

// Extended report types for detail view
export interface ReportDetail {
  id: number
  name: string
  description: string
  is_public: boolean
  tags?: string[]
  owner_id?: number
  created_at: string
  updated_at: string | null
  queries: QueryDetail[]
  tabs?: TabDetail[]  // Optional: tabs with queries
  allowedDepartments?: string[]
  allowedUsers?: string[]
  dbConfig?: DatabaseConfig  // Database configuration for this report
  filterByDepartment?: boolean  // If true, automatically filter query results by user's department
  departmentFilterLevel?: string | null  // Department hierarchy level
  filterByStepDepartment?: boolean  // If true, filter by step_department column instead of department
}

export interface TabDetail {
  id: number
  name: string
  orderIndex: number
  layoutConfig?: any[]  // Grid layout configuration for queries in this tab
  report_id: number
  created_at: string
  updated_at: string | null
  queries: QueryDetail[]
}

export interface QueryDetail {
  id: number
  name: string
  sql: string
  visualization: VisualizationConfig
  orderIndex?: number
  report_id?: number
  tab_id?: number | null  // Optional: ID of the tab this query belongs to
  created_at?: string
  updated_at?: string | null
  filters: FilterDetail[]
}

export interface FilterDetail {
  id: number
  fieldName: string
  displayName: string
  type: 'date' | 'dropdown' | 'multiselect' | 'number' | 'text'
  dropdownQuery: string | null
  required: boolean
  sqlExpression?: string  // Custom SQL expression to use instead of fieldName
  dependsOn?: string | null  // Field name of the filter this filter depends on (for cascading dropdowns)
  query_id: number
  created_at: string
  updated_at: string | null
}