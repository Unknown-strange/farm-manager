import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ShoppingCart, Wheat } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { expensesApi } from '@/api/expenses'
import { feedApi } from '@/api/feed'
import { useCan } from '@/auth/useCan'
import { DateFilter, type DateRange } from '@/components/DateFilter'
import { FeedQuantityInput } from '@/components/FeedQuantityInput'
import { DateField, TextField } from '@/components/Field'
import { FormCard } from '@/components/FormCard'
import { Page } from '@/components/Page'
import { QueryState } from '@/components/QueryState'
import { RecordsTable } from '@/components/RecordsTable'
import { StatCard } from '@/components/StatCard'
import { presetRange, todayString } from '@/lib/dates'
import { formatFeed } from '@/lib/feed'
import { paged, useSave } from '@/lib/hooks'
import { formatMoney } from '@/lib/money'

export function Feed({ giving }: { giving?: boolean }) {
  if (!giving) return <FeedOverview />
  return (
    <Page title="Give Feed" narrow>
      <GiveFeedForm />
    </Page>
  )
}

function FeedOverview() {
  const { can } = useCan()
  const [range, setRange] = useState<DateRange>(() => presetRange('month', todayString()))
  const seesCosts = can('expenses:read')
  const query = useQuery({ queryKey: ['feed'], queryFn: feedApi.get })
  const bought = { ...range, category: 'feed', offset: 0, limit: 1 }
  const spent = useQuery({
    queryKey: ['expenses', bought],
    queryFn: () => expensesApi.list(bought),
    enabled: seesCosts,
    ...paged,
  })

  return (
    <Page
      title="Feed"
      right={
        can('expenses:edit') && (
          <>
            <NavLink to="/feed/give" className="btn-primary">
              <Wheat size={16} />
              Give Feed
            </NavLink>
            <NavLink to="/expenses/add?category=feed" className="btn-outline">
              <ShoppingCart size={16} />
              Buy Feed
            </NavLink>
          </>
        )
      }
    >
      <QueryState query={query}>
        {(feed) => (
          <div className="stat-grid sm:grid-cols-2">
            <StatCard
              label="Feed left"
              value={formatFeed(Number(feed.stock_kg))}
              helper={`${Number(feed.stock_kg)} kg in all`}
              variant="brand"
            />
            <StatCard label="Given today" value={formatFeed(Number(feed.given_today_kg))} />
          </div>
        )}
      </QueryState>
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-title-section text-ink">{seesCosts ? 'Money spent and feed given' : 'Feed given'}</h2>
          <DateFilter initial="month" value={range} onChange={setRange} />
        </div>
        {seesCosts && (
          <QueryState query={spent}>
            {(s) => (
              <StatCard
                label="Money spent on feed"
                value={formatMoney(s.total)}
                helper={[
                  `${s.count} ${s.count === 1 ? 'purchase' : 'purchases'}`,
                  Number(s.unpaid) > 0 && `${formatMoney(s.unpaid)} not paid yet`,
                ]
                  .filter(Boolean)
                  .join(' · ')}
                variant="warn"
              />
            )}
          </QueryState>
        )}
        <RecordsTable key={JSON.stringify(range)} filters={{ ...range, kind: 'feed' }} />
      </section>
    </Page>
  )
}

function GiveFeedForm() {
  const [kg, setKg] = useState(0)
  const [note, setNote] = useState('')
  const [day, setDay] = useState(todayString)
  const [error, setError] = useState('')
  const [formKey, setFormKey] = useState(0)
  const { data: stock } = useQuery({ queryKey: ['feed'], queryFn: feedApi.get })

  const save = useSave(
    () => feedApi.give({ kg, note: note.trim() || undefined, business_date: day }),
    (feed) => `${formatFeed(kg)} given. ${formatFeed(Number(feed.stock_kg))} left.`,
    () => {
      setKg(0)
      setNote('')
      setFormKey((k) => k + 1)
    },
  )

  return (
    <FormCard
      title="Give Feed"
      hint={stock && `Feed left: ${formatFeed(Number(stock.stock_kg))}`}
      submitLabel="Save"
      isSaving={save.isPending}
      onSubmit={() => {
        setError(kg > 0 ? '' : 'Enter how much feed was given')
        if (kg > 0) save.mutate()
      }}
    >
      <DateField value={day} onChange={setDay} />
      <FeedQuantityInput key={formKey} onChange={setKg} error={error} />
      <TextField label="Note (optional)" placeholder="e.g. Pen A, morning" value={note} onChange={setNote} />
    </FormCard>
  )
}
