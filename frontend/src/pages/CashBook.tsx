import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ArrowLeftRight, Download, Plus, Trash2 } from 'lucide-react'
import {
  cashbookApi,
  type CashBookLine,
  type MovementKind,
  type PaymentMethod,
} from '@/api/cashbook'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { CurrencyInput } from '@/components/CurrencyInput'
import { RecordDate } from '@/components/RecordDate'
import { DataTable } from '@/components/DataTable'
import { DateFilter, type DateRange } from '@/components/DateFilter'
import { ExportButton } from '@/components/ExportButton'
import { Choice, DateField, MethodChoice, TextField } from '@/components/Field'
import { FormCard } from '@/components/FormCard'
import { Modal } from '@/components/Modal'
import { Page } from '@/components/Page'
import { Pager } from '@/components/Pager'
import { QueryState } from '@/components/QueryState'
import { StatCard } from '@/components/StatCard'
import { todayString } from '@/lib/dates'
import { PAGE_SIZE, paged, useSave } from '@/lib/hooks'
import { CASH_LABEL, METHOD_LABEL } from '@/lib/labels'
import { formatMoney } from '@/lib/money'

/** Lines entered on this page; the others are corrected where they were recorded. */
const CANCELLABLE = ['owner_in', 'owner_out', 'other_income', 'transfer', 'correction']

export function CashBook() {
  const [range, setRange] = useState<DateRange>({})
  const [method, setMethod] = useState<PaymentMethod | ''>('')
  const [offset, setOffset] = useState(0)
  const [form, setForm] = useState<MovementKind | null>(null)
  const [cancelling, setCancelling] = useState<CashBookLine | null>(null)

  const filters = { ...range, method: method || undefined }
  const params = { ...filters, offset, limit: PAGE_SIZE }
  const query = useQuery({ queryKey: ['cashbook', params], queryFn: () => cashbookApi.get(params), ...paged })
  const cancel = useSave(cashbookApi.voidMovement, 'Entry cancelled', () => setCancelling(null))

  return (
    <Page
      title="Cash Book"
      right={
        <>
          <button type="button" className="btn-primary" onClick={() => setForm('owner_in')}>
            <Plus size={16} />
            Money in or out
          </button>
          <button type="button" className="btn-outline" onClick={() => setForm('transfer')}>
            <ArrowLeftRight size={16} />
            Move money
          </button>
        </>
      }
    >
      <QueryState query={query}>
        {(book) => (
          <div className="stat-grid sm:grid-cols-3">
            <StatCard label="Physical" value={formatMoney(book.balances.physical)} variant="success" />
            <StatCard label="E-cash" value={formatMoney(book.balances.ecash)} variant="intake" />
            <StatCard label="Total money we have" value={formatMoney(book.balances.total)} variant="brand" />
          </div>
        )}
      </QueryState>

      <div className="flex flex-wrap items-center gap-2">
        <DateFilter
          value={range}
          onChange={(next) => {
            setRange(next)
            setOffset(0)
          }}
        />
        <select
          aria-label="Physical or E-cash"
          value={method}
          onChange={(e) => {
            setMethod(e.target.value as PaymentMethod | '')
            setOffset(0)
          }}
          className="input-base h-[40px] w-auto text-sm"
        >
          <option value="">Physical and E-cash</option>
          <option value="physical">Physical only</option>
          <option value="ecash">E-cash only</option>
        </select>
        <ExportButton icon={<Download size={16} />} download={() => cashbookApi.exportCsv(filters)} />
      </div>

      {query.data && (
        <>
          <dl className="card p-4 grid grid-cols-2 sm:grid-cols-4 gap-4">
            {[
              ['Money at the start', formatMoney(query.data.opening)],
              ['Money in', formatMoney(query.data.money_in)],
              ['Money out', formatMoney(query.data.money_out)],
              ['Money at the end', formatMoney(query.data.closing)],
            ].map(([label, value]) => (
              <div key={label}>
                <dt className="text-helper-xs text-muted">{label}</dt>
                <dd className="text-body-medium text-ink tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          <DataTable
            data={query.data.lines}
            keyFn={(x) => `${x.kind}-${x.ref_id}-${x.date}-${x.method}-${x.amount}-${x.balance}`}
            emptyMessage="None"
            columns={[
              { key: 'date', header: 'Date', className: 'whitespace-nowrap', render: (x) => <RecordDate day={x.date} /> },
              {
                key: 'kind',
                header: 'Type',
                className: 'whitespace-nowrap',
                render: (x) => <span className="font-medium">{CASH_LABEL[x.kind] ?? x.kind}</span>,
              },
              { key: 'details', header: 'Details', render: (x) => x.details },
              { key: 'method', header: 'Where', render: (x) => METHOD_LABEL[x.method] },
              {
                key: 'in',
                header: 'In',
                align: 'right',
                className: 'whitespace-nowrap text-success',
                render: (x) => (Number(x.amount) > 0 ? formatMoney(x.amount) : ''),
              },
              {
                key: 'out',
                header: 'Out',
                align: 'right',
                className: 'whitespace-nowrap text-danger',
                render: (x) => (Number(x.amount) < 0 ? formatMoney(-Number(x.amount)) : ''),
              },
              {
                key: 'balance',
                header: 'Balance',
                align: 'right',
                className: 'whitespace-nowrap font-semibold',
                render: (x) => formatMoney(x.balance),
              },
              { key: 'by', header: 'Recorded by', render: (x) => x.user_name },
              {
                key: 'actions',
                header: '',
                render: (x) =>
                  CANCELLABLE.includes(x.kind) && (
                    <button
                      type="button"
                      className="p-2 text-muted hover:text-danger"
                      aria-label={`Cancel ${CASH_LABEL[x.kind]}`}
                      onClick={() => setCancelling(x)}
                    >
                      <Trash2 size={16} />
                    </button>
                  ),
              },
            ]}
          />
          <Pager offset={offset} count={query.data.count} onChange={setOffset} />
        </>
      )}

      {form && <MovementForm initialKind={form} onClose={() => setForm(null)} />}
      <ConfirmDialog
        isOpen={cancelling !== null}
        onClose={() => setCancelling(null)}
        onConfirm={() => cancelling?.ref_id && cancel.mutate(cancelling.ref_id)}
        isLoading={cancel.isPending}
        title="Cancel this entry?"
        confirmLabel="Yes, cancel it"
        message={
          cancelling &&
          `${CASH_LABEL[cancelling.kind]}, ${formatMoney(Math.abs(Number(cancelling.amount)))}. The balances go back to what they were without it.`
        }
      />
    </Page>
  )
}

function MovementForm({ initialKind, onClose }: { initialKind: MovementKind; onClose: () => void }) {
  const [kind, setKind] = useState(initialKind)
  const [method, setMethod] = useState<PaymentMethod>('physical')
  const [amount, setAmount] = useState('')
  const [note, setNote] = useState('')
  const [day, setDay] = useState(todayString)
  const [error, setError] = useState('')
  const isTransfer = kind === 'transfer'
  const title = isTransfer ? 'Move money' : 'Money in or out'

  const save = useSave(
    () =>
      cashbookApi.addMovement({
        kind,
        method,
        amount: Number(amount),
        note: note.trim() || undefined,
        business_date: day,
      }),
    'Saved in the Cash Book',
    onClose,
  )

  return (
    <Modal isOpen onClose={onClose} title={title}>
      <FormCard
        bare
        title={title}
        submitLabel="Save"
        isSaving={save.isPending}
        onSubmit={() => {
          setError(Number(amount) > 0 ? '' : 'Enter the amount')
          if (Number(amount) > 0) save.mutate()
        }}
      >
        {isTransfer ? (
          <Choice<PaymentMethod>
            label="Which way?"
            value={method}
            onChange={setMethod}
            options={[
              { value: 'physical', label: 'Physical to E-cash' },
              { value: 'ecash', label: 'E-cash to Physical' },
            ]}
          />
        ) : (
          <>
            <Choice<MovementKind>
              label="What happened?"
              value={kind}
              onChange={setKind}
              options={[
                { value: 'owner_in', label: 'Owner put money in' },
                { value: 'owner_out', label: 'Owner took money out' },
                { value: 'other_income', label: 'Other income' },
              ]}
            />
            <p className="text-helper-xs text-muted">
              Sales and expenses come here by themselves. Do not enter them again.
            </p>
            <MethodChoice value={method} onChange={setMethod} />
          </>
        )}
        <CurrencyInput label="Amount" placeholder="0.00" value={amount} onChange={setAmount} error={error} />
        <TextField label="What was it for? (optional)" value={note} onChange={setNote} />
        <DateField value={day} onChange={setDay} />
      </FormCard>
    </Modal>
  )
}
