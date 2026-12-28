import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download, Pencil, Plus, Trash2 } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  expensesApi,
  type CreateExpenseResponse,
  type Expense,
  type ExpenseFilters,
} from '@/api/expenses'
import { useCan } from '@/auth/useCan'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { RecordDate } from '@/components/RecordDate'
import { DataTable } from '@/components/DataTable'
import { DateFilter, type DateRange } from '@/components/DateFilter'
import { ExpenseForm } from '@/components/ExpenseForm'
import { ExportButton } from '@/components/ExportButton'
import { Modal } from '@/components/Modal'
import { Page } from '@/components/Page'
import { Pager } from '@/components/Pager'
import { QueryState } from '@/components/QueryState'
import { StatCard } from '@/components/StatCard'
import { formatFeed } from '@/lib/feed'
import { PAGE_SIZE, paged, useCategories, useSave } from '@/lib/hooks'
import { METHOD_LABEL } from '@/lib/labels'
import { formatMoney } from '@/lib/money'

/** What was really used to pay: part payments can mix physical and e-cash. */
const paidWith = (e: Expense): string => {
  if (!Number(e.amount_paid)) return ''
  const methods = e.payments.length ? e.payments.map((p) => p.payment_method) : [e.payment_method]
  return [...new Set(methods)].map((m) => METHOD_LABEL[m]).join(' + ')
}

const STATUS = {
  paid: <span className="badge-sale">Paid</span>,
  partial: <span className="badge-received whitespace-nowrap">Part paid</span>,
  unpaid: <span className="badge-cracked whitespace-nowrap">Not paid</span>,
}

export function Expenses({ adding }: { adding?: boolean }) {
  const { can } = useCan()
  const [searchParams] = useSearchParams()
  const startCategory = searchParams.get('category') ?? ''
  const [undo, setUndo] = useState<CreateExpenseResponse | null>(null)

  return (
    <Page
      title={adding ? 'Add Expense' : 'Expenses'}
      right={
        !adding &&
        can('expenses:create') && (
          <Link to="/expenses/add" className="btn-primary">
            <Plus size={16} />
            Add Expense
          </Link>
        )
      }
    >
      {adding && (
        <>
          {undo && <UndoBanner key={undo.id} created={undo} onGone={() => setUndo(null)} />}
          <ExpenseForm
            key={startCategory}
            initialCategory={startCategory}
            onSaved={(created) => created && can('expenses:undo_own') && setUndo(created)}
          />
        </>
      )}
      {!adding && <ExpenseList />}
    </Page>
  )
}

function UndoBanner({ created, onGone }: { created: CreateExpenseResponse; onGone: () => void }) {
  const undo = useSave(() => expensesApi.undo(created.id), 'Expense removed', onGone)
  useEffect(() => {
    const timer = setTimeout(onGone, Math.max(0, new Date(created.undo_until).getTime() - Date.now()))
    return () => clearTimeout(timer)
    // The banner is remounted for each new expense, so one timer is enough
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  return (
    <div role="status" className="card max-w-form mx-auto p-4 flex items-center justify-between gap-3">
      <p className="text-body-default text-ink">Expense saved. Made a mistake?</p>
      <button type="button" className="btn-outline" disabled={undo.isPending} onClick={() => undo.mutate()}>
        Undo
      </button>
    </div>
  )
}

function ExpenseList() {
  const canEdit = useCan('expenses:edit')
  const { categories, nameOf } = useCategories()
  const [range, setRange] = useState<DateRange>({})
  const [category, setCategory] = useState('')
  const [status, setStatus] = useState<'' | 'paid' | 'unpaid'>('')
  const [offset, setOffset] = useState(0)
  const [editing, setEditing] = useState<Expense | null>(null)
  const [cancelling, setCancelling] = useState<Expense | null>(null)

  const filters: ExpenseFilters = {
    ...range,
    category: category || undefined,
    status: status || undefined,
  }
  const params = { ...filters, offset, limit: PAGE_SIZE }
  const query = useQuery({ queryKey: ['expenses', params], queryFn: () => expensesApi.list(params), ...paged })
  const cancel = useSave(expensesApi.voidExpense, 'Expense cancelled', () => setCancelling(null))

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <DateFilter
          value={range}
          onChange={(next) => {
            setRange(next)
            setOffset(0)
          }}
        />
        <select
          aria-label="Category"
          value={category}
          onChange={(e) => {
            setCategory(e.target.value)
            setOffset(0)
          }}
          className="input-base h-[40px] w-auto text-sm"
        >
          <option value="">All categories</option>
          {categories.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Paid or not"
          value={status}
          onChange={(e) => {
            setStatus(e.target.value as typeof status)
            setOffset(0)
          }}
          className="input-base h-[40px] w-auto text-sm"
        >
          <option value="">Paid and not paid</option>
          <option value="paid">Paid</option>
          <option value="unpaid">Not fully paid</option>
        </select>
        <ExportButton icon={<Download size={16} />} download={() => expensesApi.exportCsv(filters)} />
      </div>

      <QueryState query={query}>
        {(page) => (
          <>
            <div className="stat-grid sm:grid-cols-3">
              <StatCard label="Total expenses" value={formatMoney(page.total)} helper={`${page.count} in this list`} />
              <StatCard label="Paid" value={formatMoney(page.paid)} variant="success" />
              <StatCard label="Not paid yet" value={formatMoney(page.unpaid)} variant="warn" />
            </div>
            {Object.keys(page.by_category).length > 0 && (
              <div className="card p-4 flex flex-wrap gap-x-6 gap-y-2" aria-label="Total for each category">
                {Object.entries(page.by_category)
                  .sort((a, b) => Number(b[1]) - Number(a[1]))
                  .map(([slug, amount]) => (
                    <p key={slug} className="text-sm text-muted">
                      {nameOf(slug)} <span className="font-semibold text-ink tabular-nums">{formatMoney(amount)}</span>
                    </p>
                  ))}
              </div>
            )}
            <DataTable
              data={page.items}
              keyFn={(e) => String(e.id)}
              emptyMessage="None"
              columns={[
                { key: 'date', header: 'Date', className: 'whitespace-nowrap', render: (e) => <RecordDate day={e.business_date} /> },
                { key: 'category', header: 'Category', render: (e) => nameOf(e.category) },
                {
                  key: 'name',
                  header: 'What it was for',
                  render: (e) => (
                    <>
                      {e.name}
                      {(e.feed_kg || e.quantity) && (
                        <span className="block text-helper-xs text-muted">
                          {e.feed_kg ? formatFeed(Number(e.feed_kg)) : e.quantity}
                        </span>
                      )}
                    </>
                  ),
                },
                { key: 'method', header: 'Paid with', render: paidWith },
                {
                  key: 'amount',
                  header: 'Amount',
                  align: 'right',
                  className: 'whitespace-nowrap',
                  render: (e) => <span className="font-semibold">{formatMoney(e.amount)}</span>,
                },
                { key: 'status', header: 'Status', render: (e) => STATUS[e.payment_status ?? 'paid'] },
                { key: 'by', header: 'Recorded by', render: (e) => e.created_by_name },
                {
                  key: 'actions',
                  header: '',
                  align: 'right',
                  render: (e) =>
                    canEdit && (
                      <div className="flex justify-end gap-1">
                        <button
                          type="button"
                          className="p-2 text-muted hover:text-brand"
                          aria-label={`Correct ${e.name}`}
                          onClick={() => setEditing(e)}
                        >
                          <Pencil size={16} />
                        </button>
                        <button
                          type="button"
                          className="p-2 text-muted hover:text-danger"
                          aria-label={`Cancel ${e.name}`}
                          onClick={() => setCancelling(e)}
                        >
                          <Trash2 size={16} />
                        </button>
                      </div>
                    ),
                },
              ]}
            />
            <Pager offset={offset} count={page.count} onChange={setOffset} />
          </>
        )}
      </QueryState>

      {editing && (
        <Modal isOpen onClose={() => setEditing(null)} title="Correct expense">
          <ExpenseForm expense={editing} onSaved={() => setEditing(null)} />
        </Modal>
      )}
      <ConfirmDialog
        isOpen={cancelling !== null}
        onClose={() => setCancelling(null)}
        onConfirm={() => cancelling && cancel.mutate(cancelling.id)}
        isLoading={cancel.isPending}
        title="Cancel this expense?"
        confirmLabel="Yes, cancel it"
        message={
          cancelling &&
          `${cancelling.name}, ${formatMoney(cancelling.amount)}. Money paid goes back to the balance${
            cancelling.feed_kg ? ' and the feed leaves the stock' : ''
          }.`
        }
      />
    </>
  )
}
