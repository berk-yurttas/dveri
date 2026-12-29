// Run with: node --test src/utils/rowDetail.test.mjs   (from dtfrontend/)
// Zero-dependency: transpiles rowDetail.ts with the project's TypeScript compiler.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import ts from 'typescript'

const source = readFileSync(new URL('./rowDetail.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 },
})
const mod = await import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'))

const columns = ['part_no', 'order', 'qty']
const row = ["mm-0001", "25Y'01", 4]

test('fillRowPlaceholders quotes and escapes injected values', () => {
  const sql = "SELECT * FROM t WHERE p = {{part_no}} AND o = {{order}} AND p2 = {{part_no}}"
  assert.equal(
    mod.fillRowPlaceholders(sql, ['part_no', 'order'], columns, row),
    "SELECT * FROM t WHERE p = 'mm-0001' AND o = '25Y''01' AND p2 = 'mm-0001'"
  )
})

test('fillRowPlaceholders leaves fields that are not in paramFields or columns untouched', () => {
  assert.equal(mod.fillRowPlaceholders('{{qty}} {{missing}}', ['missing'], columns, row), '{{qty}} {{missing}}')
})

test('fillRowPlaceholders handles regex characters in column names and NULL values', () => {
  assert.equal(mod.fillRowPlaceholders('x = {{a.b(1)}}', ['a.b(1)'], ['a.b(1)'], [null]), 'x = NULL')
})

test('fillUrlTemplate URL-encodes column values and keeps unknown placeholders', () => {
  assert.equal(
    mod.fillUrlTemplate('/docs/cmm/{{part_no}}.pdf?o={{order}}&x={{nope}}', columns, row),
    "/docs/cmm/mm-0001.pdf?o=25Y'01&x={{nope}}".replace("25Y'01", encodeURIComponent("25Y'01"))
  )
})

test('isSafeHref allows http(s), relative and blocks javascript/data', () => {
  assert.equal(mod.isSafeHref('https://x.y/a.pdf'), true)
  assert.equal(mod.isSafeHref('/docs/a.pdf'), true)
  assert.equal(mod.isSafeHref('docs/a.pdf'), true)
  assert.equal(mod.isSafeHref(' JavaScript:alert(1)'), false)
  assert.equal(mod.isSafeHref('data:text/html,x'), false)
  assert.equal(mod.isSafeHref(''), false)
})

test('rowToDetailItems maps first result row to label/value pairs and formats null as dash', () => {
  assert.deepEqual(mod.rowToDetailItems(['A', 'B'], [[1, null], [9, 9]]), [
    { label: 'A', value: '1' },
    { label: 'B', value: '-' },
  ])
  assert.deepEqual(mod.rowToDetailItems(['A'], []), [])
})

test('buildOperationSteps uses first column as title and second as subtitle', () => {
  assert.deepEqual(mod.buildOperationSteps(['step', 'note'], [['Malzeme', 'Not alındı'], ['CMM', null]]), [
    { title: 'Malzeme', subtitle: 'Not alındı' },
    { title: 'CMM', subtitle: '' },
  ])
  assert.deepEqual(mod.buildOperationSteps(['only'], [['İşleme']]), [{ title: 'İşleme', subtitle: '' }])
})

test('computeDurationBars: value/total columns give a clamped percent and a "col / col" label', () => {
  assert.deepEqual(mod.computeDurationBars(['Üretim süresi', 'Toplam süre'], [[42, 96]]), [
    { label: 'Üretim süresi / Toplam süre', value: 42, total: 96, percent: 44 },
  ])
  assert.equal(mod.computeDurationBars(['a', 'b'], [[200, 100]])[0].percent, 100)
  assert.equal(mod.computeDurationBars(['a', 'b'], [[5, 0]])[0].percent, 0)
})

test('computeDurationBars: leading text column becomes the label, single number is a percent', () => {
  assert.deepEqual(mod.computeDurationBars(['ad', 'v', 't'], [['Kesme', '3', '12']]), [
    { label: 'Kesme', value: 3, total: 12, percent: 25 },
  ])
  assert.deepEqual(mod.computeDurationBars(['oran'], [[37.6]]), [
    { label: 'oran', value: 37.6, total: 100, percent: 38 },
  ])
  assert.deepEqual(mod.computeDurationBars(['x'], [['abc']]), [])
})

test('isSafeHref blocks schemes obfuscated with tabs/newlines/control chars (browsers strip them)', () => {
  assert.equal(mod.isSafeHref('java\tscript:alert(1)'), false)
  assert.equal(mod.isSafeHref('java\nscript:alert(1)'), false)
  assert.equal(mod.isSafeHref('\u0001javascript:alert(1)'), false)
  assert.equal(mod.isSafeHref('/docs/a b.pdf'), true)
})

// SHARED CASE TABLE: keep identical in rowDetail.test.mjs and rowDetailConfig.test.mjs so the
// runtime (isSafeHref) and the editor (isSafeLinkTemplate) cannot drift.
const HREF_CASES = [
  ['https://x/{{a}}', true],
  ['HTTP://x.y/a.pdf', true],
  ['/docs/a.pdf', true],
  ['docs/a.pdf', true],
  ['?q=1', true],
  ['#top', true],
  ['javascript:alert(1)', false],
  [' JavaScript:alert(1)', false],
  ['java\tscript:alert(1)', false],
  ['java\nscript:alert(1)', false],
  ['\u0001javascript:alert(1)', false],
  ['data:text/html,x', false],
  ['ftp://x/a', false],
  ['file://fileserver/share/rapor.pdf', true],
  ['FILE:///C:/Docs/{{a}}.pdf', true],
  [' file://fileserver/a', true],
  ['file://fileserver/share/{{rapor_no}}.pdf', true],
  ['file://{{sunucu}}/share/a.pdf', false],
  ['file:{{yol}}', false],
  ['file:///{{surucu}}:/a.pdf', false],
  ['mailto:a@b.c', false],
  ['//evil.com/a', false],
  ['  //evil.com/a', false],
  ['\t//evil.com/a', false],
  ['/\t/evil.com/a', false],
  ['\\\\evil.com/a', false],
  ['/\\evil.com/a', false],
  ['\\/evil.com/a', false],
]

test('isSafeHref agrees with the shared href case table', () => {
  for (const [url, expected] of HREF_CASES) {
    assert.equal(mod.isSafeHref(url), expected, JSON.stringify(url))
  }
})

test('isFileHref detects file:// links only', () => {
  assert.equal(mod.isFileHref('file://fileserver/share/a.pdf'), true)
  assert.equal(mod.isFileHref('  FILE:///C:/a.pdf'), true)
  assert.equal(mod.isFileHref('https://x/a.pdf'), false)
  assert.equal(mod.isFileHref('/docs/file://x'), false)
})

test('filePathForCopy turns file URLs into paths File Explorer accepts', () => {
  // String.raw keeps the Windows backslashes literal.
  assert.equal(mod.filePathForCopy('file://fileserver/share/CMM%20Raporu/a.pdf'), String.raw`\\fileserver\share\CMM Raporu\a.pdf`)
  assert.equal(mod.filePathForCopy('file:///C:/Docs/%C3%B6l%C3%A7%C3%BCm.pdf'), String.raw`C:\Docs\ölçüm.pdf`)
  assert.equal(mod.filePathForCopy('file://localhost/C:/a.pdf'), String.raw`C:\a.pdf`)
  assert.equal(mod.filePathForCopy('file://srv/share/100%.pdf'), String.raw`\\srv\share\100%.pdf`) // bad escape kept as is
  assert.equal(mod.filePathForCopy('file:C:/Docs/a.pdf'), String.raw`C:\Docs\a.pdf`) // no slashes after file:
  assert.equal(mod.filePathForCopy('file://srv/share/a.pdf#page=2'), String.raw`\\srv\share\a.pdf`)
  assert.equal(mod.filePathForCopy('file:///C:/a.pdf?v=1'), String.raw`C:\a.pdf`)
})

test('sortTableRows sorts numbers numerically, text in Turkish order, empty cells last', () => {
  const data = [['b', 10], ['a', 9], [null, 2], ['ç', null], ['c', '100']]
  assert.deepEqual(mod.sortTableRows(data, 1, 'asc').map((r) => r[1]), [2, 9, 10, '100', null])
  assert.deepEqual(mod.sortTableRows(data, 1, 'desc').map((r) => r[1]), ['100', 10, 9, 2, null])
  assert.deepEqual(mod.sortTableRows(data, 0, 'asc').map((r) => r[0]), ['a', 'b', 'c', 'ç', null])
  assert.deepEqual(data[0], ['b', 10]) // input not mutated
  assert.equal(mod.sortTableRows(data, -1, 'asc'), data)
})

test('sortTableRows keeps numbers before text in mixed columns, so the order is consistent', () => {
  // By value 1.10 < 1.5, but a numeric text collation puts "1.7a" before "1.10": comparing the
  // two kinds against each other would be cyclic. Numbers form one group, text another.
  const values = [['1.7a'], [1.1], ['1.5'], [null], ['abc']]
  for (const input of [values, [...values].reverse()]) {
    assert.deepEqual(mod.sortTableRows(input, 0, 'asc').map((r) => r[0]), [1.1, '1.5', '1.7a', 'abc', null])
    assert.deepEqual(mod.sortTableRows(input, 0, 'desc').map((r) => r[0]), ['1.5', 1.1, 'abc', '1.7a', null])
  }
})

test('pageTableRows slices a page and reports the clamped page and page count', () => {
  const data = Array.from({ length: 23 }, (_, i) => [i])
  assert.deepEqual(mod.pageTableRows(data, 2, 10), { rows: data.slice(10, 20), page: 2, totalPages: 3 })
  assert.deepEqual(mod.pageTableRows(data, 9, 10), { rows: data.slice(20), page: 3, totalPages: 3 }) // clamped
  assert.deepEqual(mod.pageTableRows([], 1, 10), { rows: [], page: 1, totalPages: 1 })
})
