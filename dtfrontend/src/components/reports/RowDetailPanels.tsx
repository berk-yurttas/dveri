'use client'

import React, { useCallback, useEffect, useRef, useState } from 'react'
import type { ColumnValueColorRule, RowColorRule, RowDetailCardConfig, TracePanelConfig } from '@/types/reports'
import {
  buildOperationSteps,
  computeDurationBars,
  filePathForCopy,
  fillRowPlaceholders,
  fillUrlTemplate,
  isFileHref,
  isSafeHref,
  rowToDetailItems,
  type DetailItem,
  type DurationBar,
  type OperationStep,
} from '@/utils/rowDetail'
import { createRequestTracker, isSameOrDescendantRowKey } from '@/utils/rowDetailState'
import { TraceTableCard } from './TraceTableCard'

type Status = 'loading' | 'error' | 'ready'

export type RunQuery = (sql: string) => Promise<{ success: boolean; columns: string[]; data: any[][] }>

export interface DetailPanelState {
  queryId: number
  rowKey: string
  queryName: string
  title: string
  status: Status
  items: DetailItem[]
}

interface TraceSection<T> {
  status: Status
  items: T[]
}

export interface TraceLink {
  id: string
  title: string
  linkText: string
  href: string
  /** Set for file:// links: browsers usually block opening them, so the path can be copied. */
  copyPath: string | null
}

export interface TraceTableState {
  title: string
  status: Status
  columns: string[]
  data: any[][]
  rowColorRules?: RowColorRule[]
  columnValueColorRules?: ColumnValueColorRule[]
}

export interface TracePanelState {
  queryId: number
  rowKey: string
  queryName: string
  title: string
  operations: TraceSection<OperationStep> | null
  durations: TraceSection<DurationBar> | null
  links: TraceLink[]
  table: TraceTableState | null
}

interface OpenArgs<C> {
  queryId: number
  queryName: string
  rowKey: string
  config: C
  columns: string[]
  row: any[]
  /** Clicking the already open row closes its panel instead of reloading it. */
  toggle?: boolean
}

const DEFAULT_DETAIL_TITLE = 'Seçili Satır Detay Kartı'
const DEFAULT_TRACE_TITLE = 'Operasyon, CMM ve Test İzleri'
const DEFAULT_TABLE_TITLE = 'Detay Tablosu'

/** Max rows the report page's runQuery fetches for the detail card and trace panel queries. */
export const ROW_DETAIL_QUERY_LIMIT = 1000

const hasSql = (sql?: string) => !!sql && sql.trim() !== ''

/**
 * State + data loading for the detail card and the trace panel. Each panel has its own request
 * counter, so a late response for a previously clicked row never overwrites the newer selection.
 */
export function useRowDetailPanels(runQuery: RunQuery) {
  const runQueryRef = useRef(runQuery)
  runQueryRef.current = runQuery

  const [detailTracker] = useState(createRequestTracker)
  const [traceTracker] = useState(createRequestTracker)
  const [detail, setDetail] = useState<DetailPanelState | null>(null)
  const [trace, setTrace] = useState<TracePanelState | null>(null)
  const detailRef = useRef<DetailPanelState | null>(null)
  const traceRef = useRef<TracePanelState | null>(null)

  const commitDetail = useCallback((next: DetailPanelState | null) => {
    detailRef.current = next
    setDetail(next)
  }, [])
  const commitTrace = useCallback((next: TracePanelState | null) => {
    traceRef.current = next
    setTrace(next)
  }, [])

  const closeDetail = useCallback(
    (rowKey?: string) => {
      if (rowKey !== undefined && detailRef.current?.rowKey !== rowKey) return
      detailTracker.invalidate()
      commitDetail(null)
    },
    [commitDetail, detailTracker]
  )

  /** Closes the trace panel when it belongs to `rowKey` or to one of its nested rows. */
  const closeTrace = useCallback(
    (rowKey?: string) => {
      if (rowKey !== undefined && !isSameOrDescendantRowKey(traceRef.current?.rowKey, rowKey)) return
      traceTracker.invalidate()
      commitTrace(null)
    },
    [commitTrace, traceTracker]
  )

  const openDetail = useCallback(
    ({ queryId, queryName, rowKey, config, columns, row, toggle }: OpenArgs<RowDetailCardConfig>) => {
      if (toggle && detailRef.current?.rowKey === rowKey) {
        closeDetail()
        return
      }
      const requestId = detailTracker.begin()
      const base = { queryId, rowKey, queryName, title: config.title?.trim() || DEFAULT_DETAIL_TITLE }
      commitDetail({ ...base, status: 'loading', items: [] })
      const sql = fillRowPlaceholders(config.sql, config.paramFields, columns, row)
      runQueryRef
        .current(sql)
        .then((res) => {
          if (!detailTracker.isCurrent(requestId)) return
          if (!res.success) throw new Error('query failed')
          commitDetail({ ...base, status: 'ready', items: rowToDetailItems(res.columns, res.data) })
        })
        .catch(() => {
          if (!detailTracker.isCurrent(requestId)) return
          commitDetail({ ...base, status: 'error', items: [] })
        })
    },
    [closeDetail, commitDetail, detailTracker]
  )

  const openTrace = useCallback(
    ({ queryId, queryName, rowKey, config, columns, row, toggle }: OpenArgs<TracePanelConfig>) => {
      if (toggle && traceRef.current?.rowKey === rowKey) {
        closeTrace()
        return
      }
      const requestId = traceTracker.begin()
      const links: TraceLink[] = (config.links || [])
        // Check the template too: once filled, a file: server taken from row data is invisible.
        .filter((link) => isSafeHref(link.url))
        .map((link) => {
          const href = fillUrlTemplate(link.url, columns, row)
          return {
            id: link.id,
            title: link.title,
            linkText: link.linkText?.trim() || 'Aç',
            href,
            copyPath: isFileHref(href) ? filePathForCopy(href) : null,
          }
        })
        .filter((link) => isSafeHref(link.href))

      const hasOperations = hasSql(config.operationSql)
      const hasDurations = hasSql(config.durationSql)
      const hasTable = hasSql(config.tableSql)
      const tableBase = {
        title: config.tableTitle?.trim() || DEFAULT_TABLE_TITLE,
        rowColorRules: config.tableRowColorRules,
        columnValueColorRules: config.tableColumnValueColorRules,
      }
      commitTrace({
        queryId,
        rowKey,
        queryName,
        title: config.title?.trim() || DEFAULT_TRACE_TITLE,
        operations: hasOperations ? { status: 'loading', items: [] } : null,
        durations: hasDurations ? { status: 'loading', items: [] } : null,
        links,
        table: hasTable ? { ...tableBase, status: 'loading', columns: [], data: [] } : null,
      })

      const load = (
        sql: string,
        build: (cols: string[], data: any[][]) => any[],
        key: 'operations' | 'durations'
      ) => {
        const apply = (section: TraceSection<any>) => {
          const current = traceRef.current
          if (!traceTracker.isCurrent(requestId) || !current) return
          commitTrace({ ...current, [key]: section })
        }
        runQueryRef
          .current(fillRowPlaceholders(sql, config.paramFields, columns, row))
          .then((res) => {
            if (!res.success) throw new Error('query failed')
            apply({ status: 'ready', items: build(res.columns, res.data) })
          })
          .catch(() => apply({ status: 'error', items: [] }))
      }
      if (hasOperations) load(config.operationSql as string, buildOperationSteps, 'operations')
      if (hasDurations) load(config.durationSql as string, computeDurationBars, 'durations')
      if (hasTable) {
        const applyTable = (status: Status, cols: string[], data: any[][]) => {
          const current = traceRef.current
          if (!traceTracker.isCurrent(requestId) || !current) return
          commitTrace({ ...current, table: { ...tableBase, status, columns: cols, data } })
        }
        runQueryRef
          .current(fillRowPlaceholders(config.tableSql as string, config.paramFields, columns, row))
          .then((res) => {
            if (!res.success) throw new Error('query failed')
            applyTable('ready', res.columns, res.data)
          })
          .catch(() => applyTable('error', [], []))
      }
    },
    [closeTrace, commitTrace, traceTracker]
  )

  /** Drop both panels when they belong to the given query (its data was re-executed). */
  const clearForQuery = useCallback(
    (queryId: number) => {
      if (detailRef.current?.queryId === queryId) closeDetail()
      if (traceRef.current?.queryId === queryId) closeTrace()
    },
    [closeDetail, closeTrace]
  )

  const clearAll = useCallback(() => {
    closeDetail()
    closeTrace()
  }, [closeDetail, closeTrace])

  return { detail, trace, openDetail, openTrace, closeDetail, closeTrace, clearForQuery, clearAll }
}

// Scoped (rdp- prefixed) styles; translated 1:1 from the reference design.
const PANEL_STYLES = `
.rdp-wrap{display:grid;grid-template-columns:1fr;gap:18px;margin-top:12px;-webkit-print-color-adjust:exact;print-color-adjust:exact}
@media (min-width:1100px),print{.rdp-wrap[data-two="true"]{grid-template-columns:1.1fr .9fr}}
.rdp-panel{background:#fff;border:1px solid #e2e8f0;border-radius:14px;padding:16px;box-shadow:0 5px 18px rgba(15,23,42,.04);break-inside:avoid;page-break-inside:avoid;min-width:0}
.rdp-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:0 0 4px}
.rdp-head h2{font-size:15px;margin:0;display:flex;gap:8px;align-items:center;font-weight:700;color:#0f172a}
.rdp-muted{margin:0 0 12px;font-size:11px;color:#64748b}
.rdp-close{border:0;background:transparent;color:#64748b;font-size:20px;line-height:1;padding:2px 8px;border-radius:8px;cursor:pointer}
.rdp-close:hover{background:#f1f5f9;color:#0f172a}
.rdp-close:focus-visible{outline:2px solid #0b63c7;outline-offset:1px}
.rdp-detail{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}
.rdp-info{background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:12px;min-width:0}
.rdp-info b{display:block;font-size:11px;color:#64748b;margin-bottom:6px;font-weight:700}
.rdp-info span{font-weight:800;color:#0f172a;overflow-wrap:anywhere}
.rdp-subhead{margin:16px 0 8px;font-size:14px;color:#004b93;font-weight:700}
.rdp-timeline{display:flex;gap:8px;align-items:center;overflow:auto;padding:5px 0}
.rdp-step{min-width:118px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:12px;padding:10px;text-align:center}
.rdp-step strong{display:block;font-size:12px;color:#0f172a}
.rdp-step small{color:#64748b}
.rdp-dur p{margin:0 0 4px;font-size:12px;color:#475569}
.rdp-bar{height:8px;background:#dbeafe;border-radius:999px;overflow:hidden;margin-bottom:10px}
.rdp-bar span{display:block;height:100%;background:#0b63c7}
.rdp-cards{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.rdp-mini{border:1px solid #e2e8f0;border-radius:12px;padding:12px;background:#f8fafc}
.rdp-mini h4{margin:0 0 8px;font-size:13px;font-weight:700;color:#0f172a}
.rdp-mini p{margin:3px 0;color:#475569;font-size:12px}
.rdp-mini a{color:#0b63c7;font-weight:800;text-decoration:none}
.rdp-mini a:hover{text-decoration:underline}
.rdp-state{margin:0;font-size:12px;color:#64748b}
.rdp-state[data-error="true"]{color:#b91c1c}
.rdp-copy{margin-top:4px;border:1px solid #cbd5e1;background:#fff;color:#0f172a;font-size:11px;font-weight:700;border-radius:8px;padding:3px 8px;cursor:pointer}
.rdp-copy:hover{background:#f1f5f9}
.rdp-copy:focus-visible{outline:2px solid #0b63c7;outline-offset:1px}
.rdp-span{grid-column:1/-1}
.rdp-table{max-height:70vh;border:1px solid #e2e8f0;border-radius:10px;overflow:hidden}
/* Never display:none: screen readers can miss updates to a live region that was hidden. */
.rdp-copy-status{margin-top:8px;min-height:1em}
.rdp-path{font-family:ui-monospace,monospace;user-select:all;overflow-wrap:anywhere;color:#0f172a}
@media screen and (max-width:1100px){.rdp-cards{grid-template-columns:1fr}}
@media print{.rdp-close,.rdp-copy,.rdp-copy-status{display:none}.rdp-table{height:auto!important;max-height:none;overflow:visible}}
`

function SectionState({ status }: { status: Status }) {
  if (status === 'loading') return <p className="rdp-state" role="status">Yükleniyor...</p>
  if (status === 'error') return <p className="rdp-state" data-error="true" role="alert">Sorgu çalıştırılamadı</p>
  return <p className="rdp-state">Kayıt bulunamadı</p>
}

interface RowDetailPanelsProps {
  detail: DetailPanelState | null
  trace: TracePanelState | null
  onCloseDetail: () => void
  onCloseTrace: () => void
}

/** Full-width area below the widget grid that hosts the detail card and the trace panel. */
export function RowDetailPanels({ detail, trace, onCloseDetail, onCloseTrace }: RowDetailPanelsProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const seenKeys = useRef<{ detail: string | null; trace: string | null }>({ detail: null, trace: null })
  const detailCloseRef = useRef<HTMLButtonElement>(null)
  const traceCloseRef = useRef<HTMLButtonElement>(null)
  const detailKey = detail?.rowKey ?? null
  const traceKey = trace?.rowKey ?? null
  // Result of the last "Yolu kopyala": success clears itself; a failure stays visible with the
  // path as selectable text, so it can still be copied by hand.
  const [copyStatus, setCopyStatus] = useState<{ ok: boolean; path: string } | null>(null)
  const copyTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const traceKeyRef = useRef(traceKey)
  traceKeyRef.current = traceKey

  // A new trace row (or closing it) drops the previous row's copy status.
  useEffect(() => {
    if (copyTimer.current) clearTimeout(copyTimer.current)
    setCopyStatus(null)
  }, [traceKey])
  useEffect(() => () => {
    if (copyTimer.current) clearTimeout(copyTimer.current)
  }, [])

  const copyPath = (path: string) => {
    const startedFor = traceKeyRef.current
    void copyText(path).then((ok) => {
      if (traceKeyRef.current !== startedFor) return // the selected row changed meanwhile
      if (copyTimer.current) clearTimeout(copyTimer.current)
      setCopyStatus({ ok, path })
      if (ok) copyTimer.current = setTimeout(() => setCopyStatus(null), 2500)
    })
  }

  useEffect(() => {
    const opened =
      (detailKey !== null && detailKey !== seenKeys.current.detail) ||
      (traceKey !== null && traceKey !== seenKeys.current.trace)
    seenKeys.current = { detail: detailKey, trace: traceKey }
    if (opened && containerRef.current) {
      const reduce = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches
      containerRef.current.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'nearest' })
    }
  }, [detailKey, traceKey])

  // Closing must not drop focus to <body>: go to the other open panel, else back to the selected row.
  const closePanel = (closedKey: string, otherCloseButton: React.RefObject<HTMLButtonElement | null>, otherOpen: boolean, close: () => void) => {
    close()
    setTimeout(() => {
      const target = otherOpen
        ? otherCloseButton.current
        : document.querySelector<HTMLElement>(`[data-row-key="${closedKey}"]`)
      target?.focus()
    }, 0)
  }

  if (!detail && !trace) return null

  return (
    <div ref={containerRef} className="rdp-wrap" data-two={detail && trace ? 'true' : 'false'} data-testid="row-detail-panels">
      <style>{PANEL_STYLES}</style>
      {detail && (
        <section className="rdp-panel" aria-label={detail.title} data-testid="row-detail-card">
          <div className="rdp-head">
            <h2><span aria-hidden="true">◉</span> {detail.title}</h2>
            <button ref={detailCloseRef} type="button" className="rdp-close" aria-label={`${detail.title} panelini kapat`} onClick={() => closePanel(detail.rowKey, traceCloseRef, !!trace, onCloseDetail)}>×</button>
          </div>
          <p className="rdp-muted">{detail.queryName}</p>
          {detail.status === 'ready' && detail.items.length > 0 ? (
            <div className="rdp-detail">
              {detail.items.map((item, index) => (
                <div className="rdp-info" key={`${index}-${item.label}`}>
                  <b>{item.label}</b>
                  <span>{item.value}</span>
                </div>
              ))}
            </div>
          ) : (
            <SectionState status={detail.status} />
          )}
        </section>
      )}
      {trace && (
        <section className="rdp-panel" aria-label={trace.title} data-testid="row-trace-panel">
          <div className="rdp-head">
            <h2><span aria-hidden="true">▣</span> {trace.title}</h2>
            <button ref={traceCloseRef} type="button" className="rdp-close" aria-label={`${trace.title} panelini kapat`} onClick={() => closePanel(trace.rowKey, detailCloseRef, !!detail, onCloseTrace)}>×</button>
          </div>
          <p className="rdp-muted">{trace.queryName}</p>
          {trace.operations && (
            <>
              <h3 className="rdp-subhead">Operasyon Akışı</h3>
              {trace.operations.status === 'ready' && trace.operations.items.length > 0 ? (
                <div className="rdp-timeline">
                  {trace.operations.items.map((step, index) => (
                    <div className="rdp-step" key={index}>
                      <strong>{step.title}</strong>
                      <small>{step.subtitle}</small>
                    </div>
                  ))}
                </div>
              ) : (
                <SectionState status={trace.operations.status} />
              )}
            </>
          )}
          {trace.durations && (
            <>
              <h3 className="rdp-subhead">Süre Dağılımı</h3>
              {trace.durations.status === 'ready' && trace.durations.items.length > 0 ? (
                <div className="rdp-dur">
                  {trace.durations.items.map((bar, index) => (
                    <div key={index}>
                      <p>{bar.label}</p>
                      <div className="rdp-bar" role="progressbar" aria-label={bar.label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={bar.percent}>
                        <span style={{ width: `${bar.percent}%` }} />
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <SectionState status={trace.durations.status} />
              )}
            </>
          )}
          {trace.links.length > 0 && (
            <>
              <h3 className="rdp-subhead">Doküman Linkleri</h3>
              <div className="rdp-cards">
                {trace.links.map((link) => (
                  <div className="rdp-mini" key={link.id}>
                    <h4>{link.title}</h4>
                    <p><a href={link.href} target="_blank" rel="noopener noreferrer">{link.linkText}</a></p>
                    {link.copyPath !== null && (
                      <button
                        type="button"
                        className="rdp-copy"
                        title={`${link.copyPath} — tarayıcı açmazsa Dosya Gezgini'ne yapıştırın`}
                        onClick={() => copyPath(link.copyPath as string)}
                      >
                        Yolu kopyala
                      </button>
                    )}
                  </div>
                ))}
              </div>
              {/* The one live region for copy results; visible, so sighted users see failures too. */}
              <p className="rdp-state rdp-copy-status" role="status" data-error={copyStatus && !copyStatus.ok ? 'true' : undefined}>
                {copyStatus?.ok && 'Dosya yolu kopyalandı. Dosya Gezgini\'nin adres çubuğuna yapıştırabilirsiniz.'}
                {copyStatus && !copyStatus.ok && (
                  <>
                    Yol kopyalanamadı. Elle seçip kopyalayın: <code className="rdp-path">{copyStatus.path}</code>
                  </>
                )}
              </p>
            </>
          )}
        </section>
      )}
      {trace?.table && (
        <section className="rdp-panel rdp-span" aria-label={trace.table.title} data-testid="row-trace-table-card">
          <div className="rdp-head">
            <h2><span aria-hidden="true">▦</span> {trace.table.title}</h2>
          </div>
          <p className="rdp-muted">{trace.queryName}</p>
          {trace.table.status === 'ready' && trace.table.data.length > 0 ? (
            <TraceTableCard
              key={trace.rowKey} // safeguard: a fresh sort/page per row (a row switch also remounts via 'loading')
              title={trace.table.title}
              columns={trace.table.columns}
              data={trace.table.data}
              rowColorRules={trace.table.rowColorRules}
              columnValueColorRules={trace.table.columnValueColorRules}
              truncatedAt={trace.table.data.length >= ROW_DETAIL_QUERY_LIMIT ? ROW_DETAIL_QUERY_LIMIT : undefined}
            />
          ) : (
            <SectionState status={trace.table.status} />
          )}
        </section>
      )}
    </div>
  )
}

/** Copies text; navigator.clipboard needs a secure (https) page, so fall back to execCommand on http. */
async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    // fall through to the textarea fallback
  }
  const area = document.createElement('textarea')
  area.value = text
  area.setAttribute('readonly', '')
  area.style.position = 'fixed'
  area.style.opacity = '0'
  document.body.appendChild(area)
  const active = document.activeElement as HTMLElement | null
  area.select()
  let ok = false
  try {
    ok = document.execCommand('copy')
  } catch {
    ok = false
  }
  document.body.removeChild(area)
  active?.focus()
  return ok
}
