import { useState } from 'react'
import { Pencil, Trash2 } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { eventsApi } from '@/api/events'
import { expensesApi } from '@/api/expenses'
import { feedApi } from '@/api/feed'
import { recordsApi, type FarmRecord, type RecordFilters } from '@/api/records'
import type { PaymentMethod } from '@/api/cashbook'
import { useAuth } from '@/auth/AuthContext'
import { useCan } from '@/auth/useCan'
import { todayString } from '@/lib/dates'
import { formatEggs } from '@/lib/eggs'
import { formatFeed } from '@/lib/feed'
import { PAGE_SIZE, paged, useCategories, useEggsPerCrate, useSave } from '@/lib/hooks'
import { METHOD_LABEL, recordLabel } from '@/lib/labels'
import { formatMoney } from '@/lib/money'
import { ConfirmDialog } from './ConfirmDialog'
import { CurrencyInput } from './CurrencyInput'
import { RecordDate } from './RecordDate'
import { DataTable } from './DataTable'
import { EggQuantityInput } from './EggQuantityInput'
import { MethodChoice, TextField } from './Field'
import { FormCard } from './FormCard'
import { Modal } from './Modal'
import { Pager } from './Pager'
import { QueryState } from './QueryState'

const cancelRecord = (r: FarmRecord): Promise<unknown> => {
  if (r.kind === 'feed') return feedApi.cancelGiven(r.id)
  if (r.kind === 'expense') return expensesApi.voidExpense(r.id)
  return eventsApi.voidEvent(r.id)
}

/** Records, newest first, with the corrections each person is allowed to make. Give it a new `key` when filters change. */
export function RecordsTable({ filters }: { filters: RecordFilters }) {
  const { user } = useAuth()
  const { can } = useCan()
  const perCrate = useEggsPerCrate()
  const { nameOf } = useCategories()
  const [offset, setOffset] = useState(0)
  const [editing, setEditing] = useState<FarmRecord | null>(null)
  const [cancelling, setCancelling] = useState<FarmRecord | null>(null)
  const params = { ...filters, offset, limit: PAGE_SIZE }
  const query = useQuery({ queryKey: ['records', params], queryFn: () => recordsApi.list(params), ...paged })
  const cancel = useSave(cancelRecord, 'Record cancelled', () => setCancelling(null))

  const isMineToday = (r: FarmRecord) => r.user_id === user?.id && r.business_date === todayString()
  const canEdit = (r: FarmRecord) =>
    r.kind !== 'expense' && r.kind !== 'feed' && (can('events:edit_all') || (can('events:edit_own') && isMineToday(r)))
  const canCancel = (r: FarmRecord) => {
    if (r.kind === 'expense') return can('expenses:edit')
    if (can('events:void_all')) return true
    return can(r.kind === 'feed' ? 'feed:give' : 'events:void_own') && isMineToday(r)
  }
  const describe = (r: FarmRecord) => (r.kind === 'expense' && r.category ? nameOf(r.category) : recordLabel(r))
  const quantity = (r: FarmRecord) =>
    r.eggs ? formatEggs(r.eggs, perCrate) : r.kg ? formatFeed(Number(r.kg)) : ''

  return (
    <QueryState query={query}>
      {(page) => (
        <div className="space-y-4">
          <DataTable
            data={page.items}
            keyFn={(r) => `${r.kind}-${r.id}`}
            emptyMessage="None"
            columns={[
              { key: 'date', header: 'Date', className: 'whitespace-nowrap', render: (r) => <RecordDate day={r.business_date} /> },
              { key: 'type', header: 'Type', render: (r) => <span className="font-medium">{describe(r)}</span> },
              { key: 'details', header: 'Details', render: (r) => r.details },
              { key: 'quantity', header: 'Quantity', className: 'whitespace-nowrap', render: quantity },
              {
                key: 'amount',
                header: 'Amount',
                align: 'right',
                className: 'whitespace-nowrap',
                render: (r) => (r.amount == null ? '' : formatMoney(r.amount)),
              },
              {
                key: 'paid',
                header: 'Paid with',
                render: (r) =>
                  r.amount == null ? (
                    ''
                  ) : !r.paid ? (
                    <span className="badge-cracked whitespace-nowrap">Not fully paid</span>
                  ) : r.is_borrowed ? (
                    <span className="badge-sale">Paid</span>
                  ) : (
                    r.payment_method && METHOD_LABEL[r.payment_method]
                  ),
              },
              ...(filters.mine ? [] : [{ key: 'by', header: 'Recorded by', render: (r: FarmRecord) => r.user_name }]),
              {
                key: 'actions',
                header: '',
                align: 'right',
                render: (r) => (
                  <div className="flex justify-end gap-1">
                    {canEdit(r) && (
                      <button
                        type="button"
                        className="p-2 text-muted hover:text-brand"
                        aria-label={`Correct ${describe(r)}`}
                        onClick={() => setEditing(r)}
                      >
                        <Pencil size={16} />
                      </button>
                    )}
                    {canCancel(r) && (
                      <button
                        type="button"
                        className="p-2 text-muted hover:text-danger"
                        aria-label={`Cancel ${describe(r)}`}
                        onClick={() => setCancelling(r)}
                      >
                        <Trash2 size={16} />
                      </button>
                    )}
                  </div>
                ),
              },
            ]}
          />
          <Pager offset={offset} count={page.count} onChange={setOffset} />
          {editing && <EditRecord record={editing} perCrate={perCrate} onClose={() => setEditing(null)} />}
          <ConfirmDialog
            isOpen={cancelling !== null}
            onClose={() => setCancelling(null)}
            onConfirm={() => cancelling && cancel.mutate(cancelling)}
            isLoading={cancel.isPending}
            title="Cancel this record?"
            confirmLabel="Yes, cancel it"
            message={
              cancelling &&
              `${describe(cancelling)}, ${[quantity(cancelling), cancelling.amount != null && formatMoney(cancelling.amount)]
                .filter(Boolean)
                .join(', ')}. The balances go back to what they were without it.`
            }
          />
        </div>
      )}
    </QueryState>
  )
}

function EditRecord({ record, perCrate, onClose }: { record: FarmRecord; perCrate: number; onClose: () => void }) {
  const isSale = record.kind === 'sold'
  const [eggs, setEggs] = useState(record.eggs ?? 0)
  const [amount, setAmount] = useState(String(Number(record.amount ?? 0)))
  const [method, setMethod] = useState<PaymentMethod>(record.payment_method ?? 'physical')
  const [note, setNote] = useState(record.details ?? '')
  const [errors, setErrors] = useState<{ eggs?: string; amount?: string }>({})
  const hasEggs = Boolean(record.eggs)

  const save = useSave(
    () =>
      eventsApi.updateEvent(record.id, {
        eggs: hasEggs ? eggs : undefined,
        amount: isSale ? Number(amount) : undefined,
        payment_method: isSale ? method : undefined,
        note: note.trim(),
      }),
    'Record corrected',
    onClose,
  )
  const submit = () => {
    const found = {
      eggs: hasEggs && eggs <= 0 ? 'Enter how many eggs' : undefined,
      amount: isSale && !(Number(amount) > 0) ? 'Enter the amount' : undefined,
    }
    setErrors(found)
    if (!found.eggs && !found.amount) save.mutate()
  }

  return (
    <Modal isOpen onClose={onClose} title={`Correct: ${recordLabel(record)}`}>
      <FormCard bare title="Correct record" submitLabel="Save correction" isSaving={save.isPending} onSubmit={submit}>
        {hasEggs && <EggQuantityInput value={eggs} onChange={setEggs} perCrate={perCrate} error={errors.eggs} />}
        {isSale && (
          <CurrencyInput label="Total amount" value={amount} onChange={setAmount} error={errors.amount} />
        )}
        {isSale && !record.is_borrowed && <MethodChoice label="Paid with" value={method} onChange={setMethod} />}
        <TextField label="Note" value={note} onChange={setNote} />
      </FormCard>
    </Modal>
  )
}
