import { useState } from 'react'
import { Plus } from 'lucide-react'
import type { PaymentMethod } from '@/api/cashbook'
import { expensesApi, type CreateExpenseResponse, type Expense } from '@/api/expenses'
import { useCan } from '@/auth/useCan'
import { todayString } from '@/lib/dates'
import { useCategories, useSave } from '@/lib/hooks'
import { CurrencyInput } from './CurrencyInput'
import { FeedQuantityInput } from './FeedQuantityInput'
import { Choice, DateField, MethodChoice, TextField } from './Field'
import { FormCard } from './FormCard'

interface ExpenseFormProps {
  /** Given when correcting an expense that is already saved */
  expense?: Expense
  initialCategory?: string
  onSaved?: (created?: CreateExpenseResponse) => void
}

/** The one form for spending money, buying feed and correcting an expense. */
export function ExpenseForm({ expense, initialCategory = '', onSaved }: ExpenseFormProps) {
  const isAdmin = useCan('expenses:edit')
  const { categories } = useCategories()
  const [category, setCategory] = useState(expense?.category ?? initialCategory)
  const [name, setName] = useState(expense?.name ?? '')
  const [quantity, setQuantity] = useState(expense?.quantity ?? '')
  const [feedKg, setFeedKg] = useState(Number(expense?.feed_kg ?? 0))
  const [amount, setAmount] = useState(expense ? String(Number(expense.amount)) : '')
  const [onCredit, setOnCredit] = useState(false)
  const [method, setMethod] = useState<PaymentMethod>(expense?.payment_method ?? 'physical')
  const [day, setDay] = useState(todayString)
  const [newCategory, setNewCategory] = useState<string | null>(null)
  const [errors, setErrors] = useState<{ category?: string; name?: string; amount?: string; feed?: string }>({})
  const [formKey, setFormKey] = useState(0)

  // Buying feed is for the admin only; a hidden category still shows on an expense that uses it
  const choices = categories.filter(
    (c) => (c.is_active || c.slug === expense?.category) && (isAdmin || c.slug !== 'feed'),
  )
  const isFeed = category === 'feed'
  const needsName = onCredit || (!isFeed && category !== 'crates')

  const addCategory = useSave(
    expensesApi.addCategory,
    (added) => `${added.name} added to the categories`,
    (added) => {
      setCategory(added.slug)
      setNewCategory(null)
    },
  )

  const save = useSave(
    async () => {
      const payload = {
        category,
        name: name.trim() || undefined,
        quantity: isFeed ? undefined : quantity.trim() || undefined,
        feed_kg: isFeed && feedKg > 0 ? feedKg : undefined,
        amount: Number(amount),
        payment_method: method,
      }
      if (expense) {
        await expensesApi.update(expense.id, payload)
        return undefined
      }
      return expensesApi.create({
        ...payload,
        is_borrowed: onCredit,
        business_date: day,
      })
    },
    expense ? 'Expense corrected' : 'Expense saved',
    (created) => {
      if (!expense) {
        setName('')
        setQuantity('')
        setFeedKg(0)
        setAmount('')
        setOnCredit(false)
        setFormKey((k) => k + 1)
      }
      onSaved?.(created)
    },
  )

  const submit = () => {
    const found = {
      category: category ? undefined : 'Choose a category',
      name: needsName && !name.trim() ? (onCredit ? 'Say what it was and who we owe' : 'Say what it was for') : undefined,
      amount: Number(amount) > 0 ? undefined : 'Enter the amount',
      // Old feed expenses were saved without kilograms, so correcting one does not demand them
      feed: isFeed && !expense && feedKg <= 0 ? 'Enter how much feed was bought' : undefined,
    }
    setErrors(found)
    if (!Object.values(found).some(Boolean)) save.mutate()
  }

  return (
    <FormCard
      title={isFeed && !expense ? 'Buy Feed' : 'Add Expense'}
      hint={isFeed ? 'The feed goes into stock and the cost goes into expenses, once.' : undefined}
      submitLabel={expense ? 'Save correction' : 'Save expense'}
      isSaving={save.isPending}
      onSubmit={submit}
      bare={Boolean(expense)}
    >
      {!expense && <DateField value={day} onChange={setDay} />}

      <div className="space-y-1.5">
        <label htmlFor="expense-category" className="block text-label-sm text-ink">
          Category
        </label>
        <div className="flex gap-2">
          <select
            id="expense-category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className={`input-base ${errors.category ? 'border-danger' : ''}`}
          >
            <option value="">Choose…</option>
            {choices.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name}
              </option>
            ))}
          </select>
          {isAdmin && (
            <button type="button" className="btn-outline whitespace-nowrap" onClick={() => setNewCategory('')}>
              <Plus size={16} />
              New
            </button>
          )}
        </div>
        {errors.category && <p className="text-helper-xs text-danger">{errors.category}</p>}
      </div>

      {newCategory !== null && (
        <div className="rounded border border-border bg-canvas p-3 space-y-3">
          <TextField
            label="New category name"
            placeholder="e.g. Medicine"
            value={newCategory}
            onChange={setNewCategory}
          />
          <div className="flex justify-end gap-2">
            <button type="button" className="btn-outline" onClick={() => setNewCategory(null)}>
              Cancel
            </button>
            <button
              type="button"
              className="btn-primary"
              disabled={!newCategory.trim() || addCategory.isPending}
              onClick={() => addCategory.mutate(newCategory.trim())}
            >
              Add category
            </button>
          </div>
        </div>
      )}

      {isFeed && (
        <FeedQuantityInput
          key={formKey}
          initialKg={Number(expense?.feed_kg ?? 0)}
          onChange={setFeedKg}
          error={errors.feed}
        />
      )}
      <TextField
        label={needsName ? 'What was it for?' : 'What was it for? (optional)'}
        placeholder={isFeed ? 'e.g. Layer mash from Kofi' : 'e.g. Transport to market'}
        value={name}
        onChange={setName}
        error={errors.name}
      />
      {!isFeed && (
        <TextField
          label="How many? (optional)"
          placeholder="e.g. 10 bundles"
          value={quantity}
          onChange={setQuantity}
        />
      )}
      <CurrencyInput label="Amount" placeholder="0.00" value={amount} onChange={setAmount} error={errors.amount} />

      {!expense && (
        <Choice
          label="Is it paid?"
          value={onCredit ? 'credit' : 'paid'}
          onChange={(choice) => setOnCredit(choice === 'credit')}
          options={[
            { value: 'paid', label: 'Paid now' },
            { value: 'credit', label: 'Not paid yet' },
          ]}
        />
      )}
      {onCredit ? (
        <p className="text-helper-xs text-warn">
          This goes under Creditors. Money leaves when you record the payment there.
        </p>
      ) : (
        !expense?.is_borrowed && <MethodChoice label="Paid with" value={method} onChange={setMethod} />
      )}
    </FormCard>
  )
}
