/**
 * Frontend tests. The real source files are loaded through Vite, so these check what users get.
 */
import assert from 'node:assert/strict'
import { createElement as h } from 'react'
import { renderToString } from 'react-dom/server'
import { createServer } from 'vite'

// The health check starts when the website opens; it is not wanted here
const vite = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' })
const load = (path) => vite.ssrLoadModule(path)
let passed = 0
let failed = 0

async function test(name, fn) {
  try {
    await fn()
    passed++
    console.log(`  ✓ ${name}`)
  } catch (error) {
    failed++
    console.error(`  ✗ ${name}\n`, error)
  }
}

const { toEggs, fromEggs, formatEggs } = await load('/src/lib/eggs.ts')
const { formatMoney } = await load('/src/lib/money.ts')
const { formatFeed } = await load('/src/lib/feed.ts')
const { presetRange, todayString, formatDate } = await load('/src/lib/dates.ts')
const { errorMessage } = await load('/src/api/client.ts')
const { recordLabel, RECORD_LABEL } = await load('/src/lib/labels.ts')
const { WORKER_NAV_ITEMS, ADMIN_NAV_ITEMS, staffNavItems, REDIRECTS } = await load(
  '/src/components/layout/navItems.tsx',
)

await test('Eggs convert between crates and single eggs', () => {
  assert.equal(toEggs(3, 5, 30), 95)
  assert.deepEqual(fromEggs(95, 30), { crates: 3, eggs: 5 })
  assert.equal(formatEggs(31, 30), '1 crate + 1 egg')
  assert.equal(formatEggs(54, 24), '2 crates + 6 eggs')
})

await test('Feed shows bags and kilograms: 10 bags less 20 kg is 9 bags and 30 kg', () => {
  assert.equal(formatFeed(10 * 50 - 20), '9 bags and 30 kg')
  assert.equal(formatFeed(50), '1 bag')
  assert.equal(formatFeed(0), '0 kg')
  assert.equal(formatFeed(12.5), '12.5 kg')
  assert.equal(formatFeed(0.1 + 0.2), '0.3 kg')
})

await test('Money is shown in cedis, also when the API sends text', () => {
  assert.equal(formatMoney(1250.5), 'GH₵ 1,250.50')
  assert.equal(formatMoney('20.00'), 'GH₵ 20.00')
  assert.equal(formatMoney(null), 'GH₵ 0.00')
})

await test('Date filter covers the right days', () => {
  assert.deepEqual(presetRange('all', '2026-12-28'), {})
  assert.deepEqual(presetRange('today', '2026-12-28'), { from: '2026-12-28', to: '2026-12-28' })
  assert.deepEqual(presetRange('week', '2026-12-28'), { from: '2026-12-28', to: '2026-12-28' }) // a Monday
  assert.deepEqual(presetRange('week', '2027-01-03'), { from: '2026-12-28', to: '2027-01-03' }) // a Sunday
  assert.deepEqual(presetRange('month', '2026-12-28'), { from: '2026-12-01', to: '2026-12-28' })
  assert.match(todayString(), /^\d{4}-\d{2}-\d{2}$/)
  assert.match(formatDate('2026-11-03'), /3 Nov/)
})

await test('A failed load never says "None"; an empty list does', async () => {
  const { QueryState } = await load('/src/components/QueryState.tsx')
  const show = (query) =>
    renderToString(
      h(QueryState, { query: { isFetching: false, refetch() {}, ...query }, children: (d) => (d.length ? 'rows' : 'None') }),
    )
  assert.match(show({ data: undefined, isError: false }), /Loading/)
  const broken = show({ data: undefined, isError: true })
  assert.match(broken, /Could not load/)
  assert.match(broken, /Try again/)
  assert.doesNotMatch(broken, /None/)
  assert.equal(show({ data: [], isError: false }), 'None')
})

await test('Failed requests give a message people can read', () => {
  assert.match(errorMessage(new Error('Network Error')), /Could not reach the server/)
  assert.equal(errorMessage({ response: { data: { detail: 'Not enough feed' } } }), 'Not enough feed')
  assert.match(errorMessage({ response: { data: { detail: 'Input validation failed', code: 'VALIDATION_ERROR' } } }), /check what you typed/)
  assert.match(errorMessage({ response: { data: { detail: [{}] } } }), /Something went wrong/)
})

await test('Old words are gone from the record names', () => {
  assert.equal(recordLabel({ kind: 'sold', eggs: 30, is_borrowed: true }), 'Sale on credit')
  assert.equal(recordLabel({ kind: 'sold', eggs: 0, is_borrowed: true }), 'Money lent')
  assert.equal(RECORD_LABEL.received, 'Eggs added')
})

const labels = (items) => items.map((i) => i.label)
const allow = (...granted) => (needed) => !needed || needed.split(',').some((p) => granted.includes(p))

await test('Admin menu has the 9 agreed pages; the top bar has only daily work', () => {
  assert.deepEqual(labels(ADMIN_NAV_ITEMS), [
    'Today', 'Egg Stock', 'Feed', 'Expenses', 'Cash Book', 'Reconciliation', 'Debtors', 'Records', 'Settings',
  ])
  assert.deepEqual(labels(WORKER_NAV_ITEMS.filter((i) => i.isAction)), [
    'Record Sale', 'Add Eggs', 'Cracked Eggs', 'Add Expense', 'Give Feed',
  ])
})

await test('Staff menu follows permissions', () => {
  const usual = allow('events:create', 'events:read_own', 'expenses:create', 'feed:give', 'summary:read_own')
  assert.deepEqual(labels(staffNavItems(usual)), [
    'Home', 'Record Sale', 'Add Eggs', 'Cracked Eggs', 'Add Expense', 'Give Feed', 'Settings',
  ])
  assert.deepEqual(labels(staffNavItems(allow('events:read_own', 'events:read_all'))), ['Home', 'Records', 'Settings'])
})

await test('Tables name every value, so rows can be read as cards on a phone', async () => {
  const { DataTable } = await load('/src/components/DataTable.tsx')
  const html = renderToString(
    h(DataTable, { data: [{ id: 1 }], keyFn: (r) => String(r.id), columns: [{ key: 'a', header: 'Amount', render: () => 'GH₵ 5.00' }] }),
  )
  assert.match(html, /data-label="Amount"[^>]*>GH₵ 5\.00</)
})

await test('No form offers its own way around the greyed-out date', async () => {
  const { readdir, readFile } = await import('node:fs/promises')
  const root = new URL('../src/', import.meta.url)
  for (const file of await readdir(root, { recursive: true })) {
    if (!file.endsWith('.tsx') || file.endsWith('Field.tsx') || file.endsWith('DatePicker.tsx')) continue
    assert.doesNotMatch(await readFile(new URL(file, root), 'utf8'), /type="date"/, `${file} has its own date box`)
  }
})

await test('Every menu link and old address leads to a page that exists', async () => {
  const { readFile } = await import('node:fs/promises')
  const source = await readFile(new URL('../src/App.tsx', import.meta.url), 'utf8')
  const routes = [...source.matchAll(/<Route path="([^"]+)"/g)].map((m) => `/${m[1]}`)
  const exists = (to) => routes.includes(to) || (to.startsWith('/settings') && routes.includes('/settings/:tab?'))
  for (const to of [...WORKER_NAV_ITEMS.map((i) => i.to), ...ADMIN_NAV_ITEMS.map((i) => i.to), ...Object.values(REDIRECTS)]) {
    assert.ok(exists(to), `${to} has no page`)
  }
  for (const old of ['home', 'dashboard', 'received', 'cracked', 'expense', 'my-entries', 'entries', 'history', 'end-of-day', 'manual-entry', 'beginning-entry', 'users']) {
    assert.ok(REDIRECTS[old], `${old} is not redirected`)
  }
  await load('/src/App.tsx') // every page loads without error
})

await vite.close()
console.log(`\n${passed} passed, ${failed} failed`)
process.exit(failed ? 1 : 0)
