import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Lock, LockOpen } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { closingsApi, type DailyClosing } from '@/api/closings'
import { useAuth } from '@/auth/AuthContext'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { CurrencyInput } from '@/components/CurrencyInput'
import { EggQuantityInput } from '@/components/EggQuantityInput'
import { DateField } from '@/components/Field'
import { FormCard } from '@/components/FormCard'
import { Page } from '@/components/Page'
import { QueryState } from '@/components/QueryState'
import { formatDate, todayString } from '@/lib/dates'
import { formatEggs } from '@/lib/eggs'
import { useEggsPerCrate, useSave } from '@/lib/hooks'
import { formatMoney } from '@/lib/money'

/** "GH₵ 5.00 short", "GH₵ 5.00 over" or "Correct" */
const overShort = (difference: number, format: (n: number) => string) =>
  Math.abs(difference) < 0.005 ? 'Correct' : `${format(Math.abs(difference))} ${difference < 0 ? 'short' : 'over'}`

export function Reconciliation() {
  const { user } = useAuth()
  const [params] = useSearchParams()
  // The reminder links here with the day it is about
  const [day, setDay] = useState((user?.role === 'admin' && params.get('date')) || todayString())
  const query = useQuery({ queryKey: ['closing', day], queryFn: () => closingsApi.getClosing(day) })
  return (
    <Page title="Reconciliation">
      <div className="max-w-form">
        <DateField value={day} onChange={setDay} />
      </div>
      <QueryState query={query}>
        {(closing) =>
          closing.locked ? <ReconciledDay closing={closing} /> : <CountForm key={day} closing={closing} />
        }
      </QueryState>
    </Page>
  )
}

function CountForm({ closing }: { closing: DailyClosing }) {
  const perCrate = useEggsPerCrate()
  const [eggs, setEggs] = useState(0)
  const [physical, setPhysical] = useState('')
  const [ecash, setEcash] = useState('')
  const [error, setError] = useState('')
  const [confirming, setConfirming] = useState(false)
  const expected = {
    eggs: closing.closing_eggs ?? 0,
    physical: Number(closing.expected_physical),
    ecash: Number(closing.expected_ecash),
  }
  const save = useSave(
    () =>
      closingsApi.closeDay(closing.business_date, {
        counted_eggs: eggs,
        counted_physical: Number(physical),
        counted_ecash: Number(ecash),
      }),
    'Day reconciled and locked',
    () => setConfirming(false),
  )
  return (
    <>
      <FormCard
        title={`Count for ${formatDate(closing.business_date)}`}
        hint="Count what you really have. Nobody can change that day after you reconcile it, unless you open it again."
        submitLabel="Reconcile and lock the day"
        isSaving={save.isPending}
        onSubmit={() => {
          // An empty box is not the same as counting zero
          const missing = physical === '' || ecash === ''
          setError(missing ? 'Enter both amounts. Type 0 if there is none.' : '')
          if (!missing) setConfirming(true)
        }}
      >
        <div>
          <p className="text-label-sm text-ink mb-1.5">Eggs counted</p>
          <EggQuantityInput value={eggs} onChange={setEggs} perCrate={perCrate} />
          <p className="text-helper-xs text-muted">
            The book says {formatEggs(expected.eggs, perCrate)}:{' '}
            {overShort(eggs - expected.eggs, (n) => `${n} eggs`)}
          </p>
        </div>
        <div>
          <CurrencyInput label="Physical money counted" placeholder="0.00" value={physical} onChange={setPhysical} />
          <p className="text-helper-xs text-muted mt-1">
            The book says {formatMoney(expected.physical)}
            {physical !== '' && `: ${overShort(Number(physical) - expected.physical, formatMoney)}`}
          </p>
        </div>
        <div>
          <CurrencyInput label="E-cash balance" placeholder="0.00" value={ecash} onChange={setEcash} />
          <p className="text-helper-xs text-muted mt-1">
            The book says {formatMoney(expected.ecash)}
            {ecash !== '' && `: ${overShort(Number(ecash) - expected.ecash, formatMoney)}`}
          </p>
        </div>
        {error && <p className="text-helper-xs text-danger">{error}</p>}
        <p className="text-helper-xs text-muted">Any difference is written in the Cash Book, so you can see it.</p>
      </FormCard>
      <ConfirmDialog
        isOpen={confirming}
        onClose={() => setConfirming(false)}
        onConfirm={() => save.mutate()}
        isLoading={save.isPending}
        title={`Reconcile ${formatDate(closing.business_date)}?`}
        confirmLabel="Yes, lock the day"
        message={
          <ul className="space-y-1">
            <li>Eggs: {formatEggs(eggs, perCrate)} · {overShort(eggs - expected.eggs, (n) => `${n} eggs`)}</li>
            <li>Physical: {formatMoney(physical)} · {overShort(Number(physical) - expected.physical, formatMoney)}</li>
            <li>E-cash: {formatMoney(ecash)} · {overShort(Number(ecash) - expected.ecash, formatMoney)}</li>
          </ul>
        }
      />
    </>
  )
}

function ReconciledDay({ closing }: { closing: DailyClosing }) {
  const perCrate = useEggsPerCrate()
  const [confirming, setConfirming] = useState(false)
  const unlock = useSave(
    () => closingsApi.unlockDay(closing.business_date),
    'Day opened again',
    () => setConfirming(false),
  )
  const rows = [
    ['Eggs', closing.counted_eggs, closing.closing_eggs, (n: number) => formatEggs(n, perCrate)],
    ['Physical', closing.counted_physical, closing.expected_physical, formatMoney],
    ['E-cash', closing.counted_ecash, closing.expected_ecash, formatMoney],
  ] as const
  return (
    <div className="card p-4 sm:p-6 max-w-form space-y-4">
      <p className="flex items-center gap-2 font-semibold text-ink">
        <Lock size={16} className="text-success" />
        {formatDate(closing.business_date)} is reconciled and locked
      </p>
      <dl className="divide-y divide-border text-sm">
        {rows.map(([label, counted, expected, format]) => (
          <div key={label} className="py-2 flex justify-between gap-3">
            <dt className="text-muted">{label}</dt>
            <dd className="text-ink tabular-nums text-right">
              {counted == null
                ? 'Not counted'
                : `${format(Number(counted))} · ${overShort(Number(counted) - Number(expected ?? 0), format)}`}
            </dd>
          </div>
        ))}
      </dl>
      <button type="button" className="btn-outline" onClick={() => setConfirming(true)}>
        <LockOpen size={16} />
        Open this day again
      </button>
      <ConfirmDialog
        isOpen={confirming}
        onClose={() => setConfirming(false)}
        onConfirm={() => unlock.mutate()}
        isLoading={unlock.isPending}
        title="Open this day again?"
        confirmLabel="Yes, open it"
        message="Records for that day can be changed again, and the money difference found when reconciling is taken back."
      />
    </div>
  )
}
