'use client'

import React, { useMemo, useState } from 'react'
import { TableVisualization } from '@/components/visualizations/TableVisualization'
import type { QueryData, QueryResult } from '@/components/visualizations/types'
import type { ColumnValueColorRule, RowColorRule } from '@/types/reports'
import { pageTableRows, sortTableRows } from '@/utils/rowDetail'

// Fixed id for the synthetic query: TableVisualization builds data-row-key values
// from it, and a negative id cannot collide with a real report query's rows.
const TRACE_TABLE_QUERY_ID = -1

const noop = () => {}

// Card height follows the visible rows (header + rows + pager), capped; the table scrolls beyond.
const ROW_PX = 33
const CHROME_PX = 34 + 46
const MIN_PX = 200 // TableVisualization's own minHeight; less would clip its pager
const MAX_PX = 520

interface TraceTableCardProps {
  title: string
  columns: string[]
  data: any[][]
  rowColorRules?: RowColorRule[]
  columnValueColorRules?: ColumnValueColorRule[]
  /** The query hit its row limit, so more rows may exist than are shown. */
  truncatedAt?: number
}

/**
 * The trace panel's table, rendered by the same TableVisualization as report tables.
 * Sorting and paging run on the loaded rows; there are no column filters.
 * Sort and page state is local, so it starts fresh whenever the card is remounted.
 */
export function TraceTableCard({ title, columns, data, rowColorRules, columnValueColorRules, truncatedAt }: TraceTableCardProps) {
  const [sorting, setSorting] = useState<{ column: string; direction: 'asc' | 'desc' } | null>(null)
  const [currentPage, setCurrentPage] = useState(1)
  const [pageSize, setPageSize] = useState(25)

  const sorted = useMemo(
    () => (sorting ? sortTableRows(data, columns.indexOf(sorting.column), sorting.direction) : data),
    [data, columns, sorting]
  )
  const { rows, page, totalPages } = pageTableRows(sorted, currentPage, pageSize)
  const height = Math.max(MIN_PX, Math.min(MAX_PX, CHROME_PX + rows.length * ROW_PX))

  const query = useMemo<QueryData>(
    () => ({
      id: TRACE_TABLE_QUERY_ID,
      name: title,
      sql: '',
      visualization: { type: 'table', chartOptions: { rowColorRules, columnValueColorRules } },
      orderIndex: 0,
      report_id: 0,
      created_at: '',
      updated_at: null,
      filters: [],
    }),
    [title, rowColorRules, columnValueColorRules]
  )
  const result: QueryResult = {
    query_id: TRACE_TABLE_QUERY_ID,
    query_name: title,
    columns,
    data: rows,
    total_rows: data.length,
    execution_time_ms: 0,
    success: true,
  }

  const onColumnSort = (column: string) => {
    const same = sorting?.column === column
    setSorting({ column, direction: same && sorting?.direction === 'asc' ? 'desc' : 'asc' })
    if (!same) setCurrentPage(1)
  }

  return (
    <>
      {truncatedAt !== undefined && (
        <p className="rdp-muted">İlk {truncatedAt} satır gösteriliyor; sorgu daha fazla satır döndürebilir.</p>
      )}
      <div className="rdp-table" style={{ height }} data-testid="row-trace-table">
        <TableVisualization
          query={query}
          result={result}
          sorting={sorting}
          onColumnSort={onColumnSort}
          filters={{}}
          openPopovers={{}}
          dropdownOptions={{}}
          onFilterChange={noop}
          onDebouncedFilterChange={noop}
          setOpenPopovers={noop}
          currentPage={page}
          pageSize={pageSize}
          totalPages={totalPages}
          totalRows={data.length}
          onPageChange={(next) => setCurrentPage(Math.min(Math.max(1, next), totalPages))}
          onPageSizeChange={(size) => {
            setPageSize(size)
            setCurrentPage(1)
          }}
        />
      </div>
    </>
  )
}
