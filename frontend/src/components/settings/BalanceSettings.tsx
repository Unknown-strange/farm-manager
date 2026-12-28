import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { cashbookApi } from '@/api/cashbook'
import { feedApi } from '@/api/feed'
import { settingsApi } from '@/api/settings'
import { summaryApi } from '@/api/summary'
import { CurrencyInput } from '@/components/CurrencyInput'
import { EggQuantityInput } from '@/components/EggQuantityInput'
import { FeedQuantityInput } from '@/components/FeedQuantityInput'
import { FormCard } from '@/components/FormCard'
import { QueryState } from '@/components/QueryState'
import { todayString } from '@/lib/dates'
import { useEggsPerCrate, useSave } from '@/lib/hooks'

/** Starting balances and corrections: type what is really there now. */
export function BalanceSettings() {
  const book = useQuery({ queryKey: ['summary', todayString()], queryFn: () => summaryApi.getDailyBook() })
  const money = useQuery({ queryKey: ['cashbook', 'balances'], queryFn: cashbookApi.balances })
  const feed = useQuery({ queryKey: ['feed'], queryFn: feedApi.get })
  const settings = useQuery({ queryKey: ['settings'], queryFn: settingsApi.getSettings })

  // Each form starts from the current figure, so it restarts when that figure changes
  return (
    <div className="space-y-5">
      <QueryState query={book}>{(b) => <EggsNow key={b.closing} current={b.closing} />}</QueryState>
      <QueryState query={feed}>
        {(f) => <FeedNow key={f.stock_kg} current={Number(f.stock_kg)} />}
      </QueryState>
      <QueryState query={money}>
        {(m) => (
          <MoneyNow key={`${m.physical}-${m.ecash}`} physical={Number(m.physical)} ecash={Number(m.ecash)} />
        )}
      </QueryState>
      <QueryState query={settings}>
        {(s) => <StartingMoney key={s.beginning_money} current={Number(s.beginning_money ?? 0)} />}
      </QueryState>
    </div>
  )
}

function EggsNow({ current }: { current: number }) {
  const perCrate = useEggsPerCrate()
  const [eggs, setEggs] = useState(Math.max(0, current))
  const save = useSave(() => settingsApi.updateSettings({ target_present_eggs: eggs }), 'Eggs we have corrected')
  return (
    <FormCard
      title="Eggs we have now"
      hint="Use this to start, or when the count is wrong."
      submitLabel="Save eggs"
      isSaving={save.isPending}
      onSubmit={() => save.mutate()}
    >
      <EggQuantityInput value={eggs} onChange={setEggs} perCrate={perCrate} />
    </FormCard>
  )
}

function FeedNow({ current }: { current: number }) {
  const [kg, setKg] = useState(Math.max(0, current))
  const save = useSave(() => settingsApi.updateSettings({ target_present_feed_kg: kg }), 'Feed left corrected')
  return (
    <FormCard
      title="Feed we have now"
      hint="Old feed expenses did not say how many kilograms, so enter the feed you have once to start."
      submitLabel="Save feed"
      isSaving={save.isPending}
      onSubmit={() => save.mutate()}
    >
      <FeedQuantityInput initialKg={Math.max(0, current)} onChange={setKg} />
    </FormCard>
  )
}

function MoneyNow(current: { physical: number; ecash: number }) {
  const [physical, setPhysical] = useState(current.physical.toFixed(2))
  const [ecash, setEcash] = useState(current.ecash.toFixed(2))
  const save = useSave(
    () => cashbookApi.correct({ physical: Number(physical), ecash: Number(ecash) }),
    'Money corrected',
  )
  const isReady = physical !== '' && ecash !== ''
  return (
    <FormCard
      title="Money we have now"
      hint="The difference is written in the Cash Book as a correction. If money only moved between Physical and E-cash, use Move money in the Cash Book."
      submitLabel="Save money"
      isSaving={save.isPending}
      onSubmit={() => isReady && save.mutate()}
    >
      <CurrencyInput label="Physical" value={physical} onChange={setPhysical} error={physical ? '' : 'Type 0 if there is none'} />
      <CurrencyInput label="E-cash" value={ecash} onChange={setEcash} error={ecash ? '' : 'Type 0 if there is none'} />
    </FormCard>
  )
}

function StartingMoney({ current }: { current: number }) {
  const [amount, setAmount] = useState(current.toFixed(2))
  const save = useSave(
    () => settingsApi.updateSettings({ beginning_money: Number(amount) }),
    'Starting money saved',
  )
  return (
    <FormCard
      title="Money you started the book with"
      hint="The Physical money before the first record. Changing it changes every balance after it."
      submitLabel="Save starting money"
      isSaving={save.isPending}
      onSubmit={() => amount !== '' && save.mutate()}
    >
      <CurrencyInput label="Starting money" value={amount} onChange={setAmount} error={amount ? '' : 'Type 0 if there was none'} />
    </FormCard>
  )
}
