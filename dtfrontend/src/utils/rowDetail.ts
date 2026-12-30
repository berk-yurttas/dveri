// Pure helpers for the row detail card and the child-row trace panel
// ("Operasyon, CMM ve Test İzleri"). Keep this file import-free: it is
// unit-tested by src/utils/rowDetail.test.mjs via a plain TS transpile.

const escapeRegExp = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

const placeholderRegExp = (field: string) => new RegExp(`{{${escapeRegExp(field)}}}`, 'g')

/**
 * Inject the clicked row's values into {{field}} placeholders of a SQL query.
 * Only `paramFields` that exist in `columns` are replaced. Values are single-quoted
 * with quotes escaped (same convention as expandable nested queries); null -> NULL.
 */
export function fillRowPlaceholders(sql: string, paramFields: string[], columns: string[], row: any[]): string {
  let processed = sql || ''
  for (const field of paramFields || []) {
    const index = columns.indexOf(field)
    if (index === -1) continue
    const value = row[index]
    const literal = value === null || value === undefined ? 'NULL' : `'${String(value).replace(/'/g, "''")}'`
    processed = processed.replace(placeholderRegExp(field), () => literal)
  }
  return processed
}

/** Replace {{column}} tokens in a URL template with URL-encoded values from the row. */
export function fillUrlTemplate(url: string, columns: string[], row: any[]): string {
  return (url || '').replace(/{{([^{}]+)}}/g, (match, field: string) => {
    const index = columns.indexOf(field)
    if (index === -1) return match
    const value = row[index]
    return encodeURIComponent(value === null || value === undefined ? '' : String(value))
  })
}

// Browsers drop ASCII tab/newline anywhere and leading C0 controls/space before
// resolving the scheme, so normalize the same way before inspecting it.
const normalizeHref = (url: string) => (url || '').replace(/[\t\n\r]/g, '').replace(/^[\u0000- ]+/, '').trim()

export interface TraceLinkTemplate {
  id: string
  title: string
  linkText?: string
  url: string
}

export interface TraceLinkView {
  id: string
  title: string
  linkText: string
  href: string
  /** Set for file:// links: browsers usually block opening them, so the path can be copied. */
  copyPath: string | null
}

/**
 * "Doküman Linkleri" for the clicked row. Links are used exactly as configured: no scheme,
 * host or placeholder checks (user decision, 2026-12-30). A link whose URL is empty, also after
 * filling placeholders (e.g. '{{no}}' with an empty cell), is skipped: an empty href would just
 * open the report page itself.
 */
export function buildTraceLinks(links: TraceLinkTemplate[], columns: string[], row: any[]): TraceLinkView[] {
  return (links || [])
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
    .filter((link) => link.href.trim() !== '')
}

/**
 * True for file:// links. Chrome and Edge block opening these from a web page
 * (Edge only allows it with the IntranetFileLinksEnabled policy), so the panel
 * also offers to copy the path.
 */
export function isFileHref(url: string): boolean {
  return /^file:/i.test(normalizeHref(url))
}

const safeDecode = (value: string) => {
  try {
    return decodeURIComponent(value)
  } catch {
    return value
  }
}

/** file://server/share/a.pdf -> \\server\share\a.pdf, file:///C:/a.pdf -> C:\a.pdf (URL-decoded). */
export function filePathForCopy(url: string): string {
  const rest = normalizeHref(url)
    .replace(/[?#].*$/, '')                                   // query/fragment are not part of the path
    .replace(/^file:/i, '')
    .replace(/^\/\/(localhost)?(?=\/)/i, '')
  let path: string
  if (/^\/[a-z]:/i.test(rest)) path = rest.slice(1)           // /C:/Docs -> C:/Docs
  else if (/^[a-z]:/i.test(rest)) path = rest                 // file:C:/Docs -> C:/Docs
  else if (rest.startsWith('//')) path = rest                 // //server/share (UNC)
  else if (rest.startsWith('/')) path = rest                  // /local/path
  else path = '//' + rest                                     // server/share from file://server/share
  return safeDecode(path).replace(/\//g, '\\')
}

const isEmptyCell = (value: any) => value === null || value === undefined || value === ''
const collator = new Intl.Collator('tr', { numeric: true, sensitivity: 'base' })

/**
 * Client-side sort for the trace table. Cells fall into three groups, always in this order:
 * numbers (and numeric strings) by value, then other text in Turkish order, then empty cells.
 * `direction` flips the order inside a group only; comparing numbers against text would be
 * inconsistent (1.10 < 1.5 by value, but "1.7a" < "1.10" by numeric collation). Returns a new array.
 */
export function sortTableRows(data: any[][], columnIndex: number, direction: 'asc' | 'desc'): any[][] {
  if (columnIndex < 0) return data
  const sign = direction === 'desc' ? -1 : 1
  const key = (value: any): [number, number | string] => {
    if (isEmptyCell(value)) return [2, '']
    const num = toNumber(value)
    return num !== null ? [0, num] : [1, String(value)]
  }
  return [...data].sort((a, b) => {
    const [groupX, x] = key(a[columnIndex])
    const [groupY, y] = key(b[columnIndex])
    if (groupX !== groupY) return groupX - groupY
    if (groupX === 0) return ((x as number) - (y as number)) * sign
    if (groupX === 1) return collator.compare(x as string, y as string) * sign
    return 0
  })
}

/** One page of rows; `page` is the requested 1-based page clamped to [1, totalPages]. */
export function pageTableRows(
  data: any[][],
  page: number,
  pageSize: number
): { rows: any[][]; page: number; totalPages: number } {
  const size = Math.max(1, pageSize)
  const totalPages = Math.max(1, Math.ceil(data.length / size))
  const current = Math.min(Math.max(1, page), totalPages)
  return { rows: data.slice((current - 1) * size, current * size), page: current, totalPages }
}

const displayValue = (value: any): string => (value === null || value === undefined || value === '' ? '-' : String(value))

export interface DetailItem {
  label: string
  value: string
}

/** Detail card fields: every selected column of the first result row. */
export function rowToDetailItems(columns: string[], data: any[][]): DetailItem[] {
  const first = data?.[0]
  if (!first) return []
  return columns.map((label, index) => ({ label, value: displayValue(first[index]) }))
}

export interface OperationStep {
  title: string
  subtitle: string
}

/** Operasyon Akışı: one step per row; 1st column = title, 2nd column = subtitle. */
export function buildOperationSteps(columns: string[], data: any[][]): OperationStep[] {
  return (data || []).map((row) => ({
    title: row[0] === null || row[0] === undefined ? '' : String(row[0]),
    subtitle: columns.length > 1 && row[1] !== null && row[1] !== undefined ? String(row[1]) : '',
  }))
}

export interface DurationBar {
  label: string
  value: number
  total: number
  percent: number
}

const toNumber = (value: any): number | null => {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null
  const num = Number(value)
  return Number.isFinite(num) ? num : null
}

/**
 * Süre Dağılımı: one bar per row.
 * - [value, total]           -> label "valueCol / totalCol"
 * - [label, value, total]    -> label from the text column
 * - [percent] (single number) -> treated as a 0-100 percentage
 */
export function computeDurationBars(columns: string[], data: any[][]): DurationBar[] {
  const bars: DurationBar[] = []
  for (const row of data || []) {
    const numeric: Array<{ index: number; value: number }> = []
    let textLabel: string | null = null
    row.forEach((cell, index) => {
      const num = toNumber(cell)
      if (num !== null) numeric.push({ index, value: num })
      else if (textLabel === null && cell !== null && cell !== undefined && cell !== '') textLabel = String(cell)
    })
    if (numeric.length === 0) continue

    let value: number
    let total: number
    let defaultLabel: string
    if (numeric.length === 1) {
      value = numeric[0].value
      total = 100
      defaultLabel = columns[numeric[0].index]
    } else {
      value = numeric[0].value
      total = numeric[1].value
      defaultLabel = `${columns[numeric[0].index]} / ${columns[numeric[1].index]}`
    }
    const percent = total > 0 ? Math.max(0, Math.min(100, Math.round((value / total) * 100))) : 0
    bars.push({ label: textLabel ?? defaultLabel, value, total, percent })
  }
  return bars
}
