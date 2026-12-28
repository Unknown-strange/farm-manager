import { useState } from 'react'
import { eventsApi, type DebtPayment } from '@/api/events'
import { expensesApi } from '@/api/expenses'
import type { PaymentMethod } from '@/api/cashbook'
import { todayString } from '@/lib/dates'
import { formatMoney } from '@/lib/money'
import { METHOD_LABEL } from '@/lib/labels'
import { useSave } from '@/lib/hooks'
import { CurrencyInput } from './CurrencyInput'
import { DateField, MethodChoice, TextField } from './Field'
import { FormCard } from './FormCard'
import { Modal } from './Modal'
import { RecordDate } from './RecordDate'

export interface Debt {
  id: number
  side: 'debtor' | 'creditor'
  title: string
  amount: number
  paid: number
  remaining: number
  payments: DebtPayment[]
}

/** Records a full or part payment, and shows the payments made so far. */
export function PaymentModal({ debt, onClose }: { debt: Debt; onClose: () => void }) {
  const api = debt.side === 'debtor' ? eventsApi : expensesApi
  const [amount, setAmount] = useState(debt.remaining.toFixed(2))
  const [method, setMethod] = useState<PaymentMethod>('physical')
  const [day, setDay] = useState(todayString)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')
  const [confirmingReset, setConfirmingReset] = useState(false)

  const pay = useSave(
    () =>
      api.pay(debt.id, {
        amount: Number(amount),
        payment_method: method,
        payment_date: day,
        note: note.trim() || undefined,
      }) as Promise<unknown>,
    `Payment of ${formatMoney(amount)} saved`,
    onClose,
  )
  const reset = useSave(
    () => api.unpay(debt.id) as Promise<unknown>,
    'Payments removed. The full amount is owed again.',
    onClose,
  )

  const submit = () => {
    const value = Number(amount)
    if (!(value > 0)) setError('Enter the amount paid')
    else if (value > debt.remaining) setError(`Only ${formatMoney(debt.remaining)} is left to pay`)
    else pay.mutate()
  }

  return (
    <Modal isOpen onClose={onClose} title={debt.title}>
      <div className="space-y-5">
        <dl className="grid grid-cols-3 gap-2 text-center">
          {[
            ['Total', debt.amount],
            ['Paid', debt.paid],
            ['Left', debt.remaining],
          ].map(([label, value]) => (
            <div key={label} className="rounded border border-border bg-canvas p-2">
              <dt className="text-helper-xs text-muted">{label}</dt>
              <dd className="text-currency text-ink tabular-nums">{formatMoney(value)}</dd>
            </div>
          ))}
        </dl>

        {debt.remaining > 0 && (
          <FormCard
            bare
            title={debt.side === 'debtor' ? 'Money received' : 'Money paid'}
            submitLabel="Save payment"
            isSaving={pay.isPending}
            onSubmit={submit}
          >
            <CurrencyInput
              label={debt.side === 'debtor' ? 'How much did they pay?' : 'How much did we pay?'}
              value={amount}
              onChange={setAmount}
              error={error}
            />
            <MethodChoice value={method} onChange={setMethod} />
            <DateField value={day} onChange={setDay} />
            <TextField label="Note (optional)" value={note} onChange={setNote} />
          </FormCard>
        )}

        {debt.paid > 0 && (
          <div className="border-t border-border pt-4 space-y-2">
            <h3 className="text-label-sm text-ink">Payments so far</h3>
            <ul className="divide-y divide-border text-sm">
              {debt.payments.map((p) => (
                <li key={p.id} className="py-2 flex justify-between gap-3">
                  <span className="text-muted">
                    <RecordDate day={p.payment_date} /> · {METHOD_LABEL[p.payment_method]}
                    {p.note && ` · ${p.note}`}
                    {p.created_by_name && ` · ${p.created_by_name}`}
                  </span>
                  <span className="font-semibold tabular-nums whitespace-nowrap">{formatMoney(p.amount)}</span>
                </li>
              ))}
            </ul>
            {confirmingReset ? (
              <div className="rounded border border-danger-border bg-danger-bg p-3 space-y-3 text-sm">
                <p>
                  Remove all payments on this debt? {formatMoney(debt.paid)}{' '}
                  {debt.side === 'debtor' ? 'leaves' : 'goes back into'} the Cash Book.
                </p>
                <div className="flex justify-end gap-2">
                  <button type="button" className="btn-outline" onClick={() => setConfirmingReset(false)}>
                    Keep them
                  </button>
                  <button type="button" className="btn-danger" disabled={reset.isPending} onClick={() => reset.mutate()}>
                    Remove payments
                  </button>
                </div>
              </div>
            ) : (
              <button type="button" className="text-sm text-danger underline" onClick={() => setConfirmingReset(true)}>
                Entered by mistake? Remove the payments
              </button>
            )}
          </div>
        )}
      </div>
    </Modal>
  )
}
