import { useState } from 'react'
import type { PaymentMethod } from '@/api/cashbook'
import { eventsApi } from '@/api/events'
import { CurrencyInput } from '@/components/CurrencyInput'
import { Choice, DateField, MethodChoice, TextField } from '@/components/Field'
import { FormCard } from '@/components/FormCard'
import { Page } from '@/components/Page'
import { todayString } from '@/lib/dates'
import { formatEggs } from '@/lib/eggs'
import { useEggsPerCrate, useSave } from '@/lib/hooks'
import { formatMoney } from '@/lib/money'

export function RecordSale() {
  const perCrate = useEggsPerCrate()
  const [unit, setUnit] = useState<'crates' | 'eggs'>('crates')
  const [quantity, setQuantity] = useState('')
  const [price, setPrice] = useState('')
  const [onCredit, setOnCredit] = useState(false)
  const [method, setMethod] = useState<PaymentMethod>('physical')
  const [note, setNote] = useState('')
  const [day, setDay] = useState(todayString)
  const [errors, setErrors] = useState<{ quantity?: string; price?: string; note?: string }>({})
  const [key, setKey] = useState(() => crypto.randomUUID())

  const count = parseInt(quantity, 10) || 0
  const eggs = unit === 'crates' ? count * perCrate : count
  const amount = Math.round(count * Number(price) * 100) / 100

  const save = useSave(
    () =>
      eventsApi.createEvent(
        {
          type: 'sold',
          eggs,
          amount,
          is_borrowed: onCredit,
          payment_method: method,
          note: note.trim() || undefined,
          business_date: day,
        },
        key,
      ),
    () => `Sale saved: ${formatEggs(eggs, perCrate)} for ${formatMoney(amount)}`,
    () => {
      setQuantity('')
      setPrice('')
      setOnCredit(false)
      setNote('')
      setKey(crypto.randomUUID())
    },
  )

  const submit = () => {
    const found = {
      quantity: count > 0 ? undefined : `Enter how many ${unit} were sold`,
      price: Number(price) > 0 ? undefined : 'Enter the price',
      note: onCredit && !note.trim() ? 'Enter who owes us' : undefined,
    }
    setErrors(found)
    if (!Object.values(found).some(Boolean)) save.mutate()
  }

  return (
    <Page title="Record Sale" narrow>
      <FormCard title="Record Sale" submitLabel="Save sale" isSaving={save.isPending} onSubmit={submit}>
        <DateField value={day} onChange={setDay} />
        <Choice
          label="Sold by"
          value={unit}
          onChange={(next) => {
            setUnit(next)
            setQuantity('')
            setPrice('')
          }}
          options={[
            { value: 'crates', label: 'Crates' },
            { value: 'eggs', label: 'Single eggs' },
          ]}
        />
        <TextField
          label={unit === 'crates' ? 'How many crates?' : 'How many eggs?'}
          placeholder="0"
          value={quantity}
          onChange={(text) => setQuantity(text.replace(/\D/g, ''))}
          error={errors.quantity}
        />
        <CurrencyInput
          label={unit === 'crates' ? 'Price of 1 crate' : 'Price of 1 egg'}
          placeholder="0.00"
          value={price}
          onChange={setPrice}
          error={errors.price}
        />
        <div className="rounded border border-border bg-canvas p-4">
          <p className="text-helper-xs text-muted">Total</p>
          <p className="text-display-md text-ink tabular-nums">{formatMoney(amount)}</p>
          {eggs > 0 && <p className="text-helper-xs text-muted">{formatEggs(eggs, perCrate)}</p>}
        </div>
        <Choice
          label="Is it paid?"
          value={onCredit ? 'credit' : 'paid'}
          onChange={(choice) => setOnCredit(choice === 'credit')}
          options={[
            { value: 'paid', label: 'Paid now' },
            { value: 'credit', label: 'Not paid yet' },
          ]}
        />
        {onCredit ? (
          <p className="text-helper-xs text-warn">
            The eggs leave stock now. The customer goes under Debtors until they pay.
          </p>
        ) : (
          <MethodChoice label="Paid with" value={method} onChange={setMethod} />
        )}
        <TextField
          label={onCredit ? 'Who owes us?' : 'Customer or note (optional)'}
          placeholder="e.g. Auntie Ama"
          value={note}
          onChange={setNote}
          error={errors.note}
        />
      </FormCard>
    </Page>
  )
}
