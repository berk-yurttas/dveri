// Pure helpers for the row detail card / trace panel config editors.
// Type-only imports (erased at runtime) so this file stays loadable by `node --test`.
import type {
  ColumnValueColorRule,
  RowColorRule,
  RowDetailCardConfig,
  TraceDocumentLink,
  TracePanelConfig,
} from '@/types/reports'

export function toggleParamField(current: string[] | undefined, field: string, checked: boolean): string[] {
  const list = current ?? []
  if (checked) return list.includes(field) ? list : [...list, field]
  return list.filter(f => f !== field)
}

// Selected fields whose {{field}} placeholder does not appear in the SQL. Exact match, no inner
// spaces: the runtime replaces only `{{field}}`.
export function missingPlaceholders(sql: string | undefined, paramFields: string[]): string[] {
  const text = sql ?? ''
  return paramFields.filter(field => {
    const escaped = field.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    return !new RegExp('\\{\\{' + escaped + '\\}\\}').test(text)
  })
}

export function parseFieldList(input: string): string[] {
  const result: string[] = []
  for (const part of input.split(',')) {
    const field = part.trim()
    if (field && !result.includes(field)) result.push(field)
  }
  return result
}

// Toggling off keeps the configured values (enabled: false) so toggling on again restores them.
export function setDetailCardEnabled(value: RowDetailCardConfig | undefined, enabled: boolean): RowDetailCardConfig | undefined {
  if (!value) return enabled ? { enabled: true, sql: '', paramFields: [] } : undefined
  return { ...value, enabled }
}

export function setTracePanelEnabled(value: TracePanelConfig | undefined, enabled: boolean): TracePanelConfig | undefined {
  if (!value) return enabled ? { enabled: true, paramFields: [] } : undefined
  return { ...value, enabled }
}

export function addLink(links: TraceDocumentLink[] | undefined, id: string): TraceDocumentLink[] {
  return [...(links ?? []), { id, title: '', linkText: '', url: '' }]
}

export function updateLink(links: TraceDocumentLink[] | undefined, id: string, updates: Partial<TraceDocumentLink>): TraceDocumentLink[] {
  return (links ?? []).map(link => (link.id === id ? { ...link, ...updates } : link))
}

export function removeLink(links: TraceDocumentLink[] | undefined, id: string): TraceDocumentLink[] {
  return (links ?? []).filter(link => link.id !== id)
}

// Only http(s), file:// and relative URLs are allowed. Mirrors the runtime isSafeHref in rowDetail.ts
// (same normalisation and rules; duplicated on purpose to stay import-free) except that an
// empty template is accepted while editing. Keep both test files' HREF_CASES table identical.
export function isSafeLinkTemplate(url: string): boolean {
  const trimmed = (url || '').replace(/[\t\n\r]/g, '').replace(/^[\u0000- ]+/, '').trim()
  if (trimmed === '') return true
  if (/^[\\/]{2}/.test(trimmed)) return false
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(trimmed)
  if (!scheme) return true
  const name = scheme[1].toLowerCase()
  // A file: server (or drive) must not come from a {{placeholder}}: row data would pick the SMB server.
  if (name === 'file') return !/\{\{/.test(trimmed.replace(/^file:/i, '').replace(/^[\\/]+/, '').split(/[\\/]/)[0])
  return ['http', 'https'].includes(name)
}

// Trace table colour rules: same shapes and defaults as the table visualization editor.
export function addRowColorRule(rules: RowColorRule[] | undefined, id: string): RowColorRule[] {
  return [...(rules ?? []), { id, columnName: '', operator: '>', value: '', color: '#EF4444' }]
}

export function addColumnValueColorRule(rules: ColumnValueColorRule[] | undefined, id: string): ColumnValueColorRule[] {
  return [...(rules ?? []), { id, columnName: '', value: '', color: '#10B981', matchType: 'exact' }]
}

export function updateById<T extends { id: string }>(items: T[] | undefined, id: string, updates: Partial<T>): T[] {
  return (items ?? []).map(item => (item.id === id ? { ...item, ...updates } : item))
}

export function removeById<T extends { id: string }>(items: T[] | undefined, id: string): T[] {
  return (items ?? []).filter(item => item.id !== id)
}

// Every trace-panel query, so the "missing placeholder" hint covers all of them.
export function traceSqlForHints(config: TracePanelConfig | undefined): string {
  if (!config) return ''
  return [config.operationSql, config.durationSql, config.tableSql].filter(Boolean).join('\n')
}

export function sameFieldList(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((field, i) => field === b[i])
}

// Selected fields that are no longer among the available columns (e.g. the SQL was edited).
export function staleSelectedFields(selected: string[], available: string[]): string[] {
  return selected.filter(field => !available.includes(field))
}

// True when the free-text field input no longer reflects `selected`. Both sides are
// normalized with parseFieldList so resyncing to selected.join(', ') always converges
// (a raw comparison would loop forever on duplicate/padded/comma-containing names).
export function needsTextResync(text: string, selected: string[]): boolean {
  return !sameFieldList(parseFieldList(text), parseFieldList(selected.join(', ')))
}
