import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { NavLink, Link } from 'react-router-dom'
import type { PaymentMethod } from '@/api/cashbook'
import { debtsApi, type DebtStatus } from '@/api/debts'
import { eventsApi, type EggEvent } from '@/api/events'
import type { Expense } from '@/api/expenses'
import { CurrencyInput } from '@/components/CurrencyInput'
import { RecordDate } from '@/components/RecordDate'
import { DataTable } from '@/components/DataTable'
import { EggQuantityInput } from '@/components/EggQuantityInput'
import { Choice, DateField, MethodChoice, TextField } from '@/components/Field'
import { FormCard } from '@/components/FormCard'
import { Modal } from '@/components/Modal'
import { Page } from '@/components/Page'
import { PaymentModal, type Debt } from '@/components/PaymentModal'
import { QueryState } from '@/components/QueryState'
import { StatCard } from '@/components/StatCard'
import { todayString } from '@/lib/dates'
import { formatEggs } from '@/lib/eggs'
import { useCategories, useEggsPerCrate, useSave } from '@/lib/hooks'
import { formatMoney } from '@/lib/money'

type Row = Debt & { date: string; about: string }

export function Debtors({ side }: { side: Debt['side'] }) {
  const perCrate = useEggsPerCrate()
  const { nameOf } = useCategories()
  const [status, setStatus] = useState<DebtStatus>('unpaid')
  const [paying, setPaying] = useState<Debt | null>(null)
  const [adding, setAdding] = useState(false)
  const query = useQuery({ queryKey: ['debts', status], queryFn: () => debtsApi.list(status) })
  const isDebtors = side === 'debtor'

  const toRow = (item: EggEvent | Expense, title: string, about: string): Row => ({
    id: item.id,
    side,
    title,
    about,
    date: item.business_date,
    amount: Number(item.amount),
    paid: Number(item.amount_paid),
    remaining: Number(item.amount_remaining),
    payments: item.payments,
  })

  return (
    <Page
      title={isDebtors ? 'Debtors' : 'Creditors'}
      right={
        isDebtors ? (
          <button type="button" className="btn-primary" onClick={() => setAdding(true)}>
            <Plus size={16} />
            Lent money or old debt
          </button>
        ) : (
          <Link to="/expenses/add" className="btn-primary">
            <Plus size={16} />
            Add Expense
          </Link>
        )
      }
    >
      <nav aria-label="Debts" className="flex gap-6 border-b border-border">
        {[
          ['/debtors', 'Debtors (they owe us)'],
          ['/debtors/creditors', 'Creditors (we owe)'],
        ].map(([to, label]) => (
          <NavLink
            key={to}
            to={to}
            end
            className={({ isActive }) =>
              `pb-3 -mb-px border-b-2 text-sm font-semibold ${
                isActive ? 'border-brand text-brand' : 'border-transparent text-muted hover:text-ink'
              }`
            }
          >
            {label}
          </NavLink>
        ))}
      </nav>
      <select
        aria-label="Which debts"
        value={status}
        onChange={(e) => setStatus(e.target.value as DebtStatus)}
        className="input-base h-[40px] w-auto text-sm"
      >
        <option value="unpaid">Not fully paid</option>
        <option value="paid">Paid</option>
        <option value="all">All</option>
      </select>

      <QueryState query={query}>
        {(debts) => {
          const rows = isDebtors
            ? debts.debtors.map((e) =>
                toRow(e, e.note || 'No name given', e.eggs ? formatEggs(e.eggs, perCrate) : 'Money lent'),
              )
            : debts.creditors.map((e) => toRow(e, e.name, nameOf(e.category)))
          return (
            <>
              <StatCard
                label={isDebtors ? 'They owe us' : 'We owe'}
                value={formatMoney(isDebtors ? debts.debtors_owed : debts.creditors_owed)}
                variant={isDebtors ? 'success' : 'warn'}
              />
              <DataTable
                data={rows}
                keyFn={(d) => String(d.id)}
                emptyMessage="None"
                columns={[
                  { key: 'who', header: isDebtors ? 'Who' : 'What and who', render: (d) => <span className="font-medium">{d.title}</span> },
                  { key: 'date', header: 'Date', className: 'whitespace-nowrap', render: (d) => <RecordDate day={d.date} /> },
                  { key: 'about', header: isDebtors ? 'For' : 'Category', render: (d) => d.about },
                  { key: 'amount', header: 'Total', align: 'right', className: 'whitespace-nowrap', render: (d) => formatMoney(d.amount) },
                  { key: 'paid', header: 'Paid', align: 'right', className: 'whitespace-nowrap', render: (d) => formatMoney(d.paid) },
                  {
                    key: 'left',
                    header: 'Left',
                    align: 'right',
                    className: 'whitespace-nowrap',
                    render: (d) => <span className="font-semibold">{formatMoney(d.remaining)}</span>,
                  },
                  {
                    key: 'action',
                    header: '',
                    align: 'right',
                    render: (d) => (
                      <button
                        type="button"
                        className="btn-outline whitespace-nowrap ml-auto"
                        onClick={() => setPaying(d)}
                      >
                        {d.remaining > 0 ? 'Record payment' : 'See payments'}
                      </button>
                    ),
                  },
                ]}
              />
            </>
          )
        }}
      </QueryState>
      {paying && <PaymentModal debt={paying} onClose={() => setPaying(null)} />}
      {adding && <AddDebtor perCrate={perCrate} onClose={() => setAdding(false)} />}
    </Page>
  )
}

/** Money lent out, or an egg debt from before whose eggs already left the stock. */
function AddDebtor({ perCrate, onClose }: { perCrate: number; onClose: () => void }) {
  const [kind, setKind] = useState<'lent' | 'old'>('lent')
  const [who, setWho] = useState('')
  const [amount, setAmount] = useState('')
  const [eggs, setEggs] = useState(0)
  const [method, setMethod] = useState<PaymentMethod>('physical')
  const [day, setDay] = useState(todayString)
  const [errors, setErrors] = useState<{ who?: string; amount?: string; eggs?: string }>({})
  const [key] = useState(() => crypto.randomUUID())

  const save = useSave(
    () =>
      eventsApi.createEvent(
        {
          type: 'sold',
          eggs: kind === 'old' ? eggs : 0,
          amount: Number(amount),
          is_borrowed: true,
          exclude_from_stock: true,
          payment_method: method,
          note: who.trim(),
          business_date: day,
        },
        key,
      ),
    'Debtor added',
    onClose,
  )
  const submit = () => {
    const found = {
      who: who.trim() ? undefined : 'Enter who owes us',
      amount: Number(amount) > 0 ? undefined : 'Enter the amount',
      eggs: kind === 'old' && eggs <= 0 ? 'Enter how many eggs they took' : undefined,
    }
    setErrors(found)
    if (!Object.values(found).some(Boolean)) save.mutate()
  }

  return (
    <Modal isOpen onClose={onClose} title="Add a debtor">
      <FormCard bare title="Add a debtor" submitLabel="Save" isSaving={save.isPending} onSubmit={submit}>
        <Choice<'lent' | 'old'>
          label="What do they owe for?"
          value={kind}
          onChange={setKind}
          options={[
            { value: 'lent', label: 'We lent them money' },
            { value: 'old', label: 'Old egg debt' },
          ]}
        />
        <p className="text-helper-xs text-muted">
          {kind === 'lent'
            ? 'The money leaves the Cash Book now and comes back when they pay.'
            : 'For eggs that left before. The eggs we have now does not change. For a new sale, use Record Sale.'}
        </p>
        <TextField label="Who owes us?" value={who} onChange={setWho} error={errors.who} />
        {kind === 'old' && (
          <EggQuantityInput value={eggs} onChange={setEggs} perCrate={perCrate} error={errors.eggs} />
        )}
        <CurrencyInput label="Amount" placeholder="0.00" value={amount} onChange={setAmount} error={errors.amount} />
        {kind === 'lent' && <MethodChoice label="Taken from" value={method} onChange={setMethod} />}
        <DateField value={day} onChange={setDay} />
      </FormCard>
    </Modal>
  )
}
