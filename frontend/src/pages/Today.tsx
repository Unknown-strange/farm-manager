import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { cashbookApi } from '@/api/cashbook'
import { feedApi } from '@/api/feed'
import { recordsApi } from '@/api/records'
import { summaryApi } from '@/api/summary'
import { useAuth } from '@/auth/AuthContext'
import { useCan } from '@/auth/useCan'
import { DateFilter, type DateRange } from '@/components/DateFilter'
import { Page } from '@/components/Page'
import { QueryState } from '@/components/QueryState'
import { RecordDate } from '@/components/RecordDate'
import { RecordsBrowser } from '@/components/RecordsBrowser'
import { RecordsTable } from '@/components/RecordsTable'
import { StatCard } from '@/components/StatCard'
import { formatDate, presetRange, todayString } from '@/lib/dates'
import { formatEggs } from '@/lib/eggs'
import { formatFeed } from '@/lib/feed'
import { paged, useClosingDays, useEggsPerCrate } from '@/lib/hooks'
import { formatMoney } from '@/lib/money'

export function Today() {
  const { user } = useAuth()
  const { can } = useCan()
  const today = todayString()

  return (
    <Page title={user?.role === 'admin' ? 'Today' : 'Home'} right={<span className="text-xs sm:text-body-medium text-muted"><RecordDate day={today} /></span>}>
      <ReconcileReminder />
      {can('summary:read_all') ? <FarmToday /> : <MyWork key={today} />}
      {can('summary:read_all') && (can('events:read_own') || can('events:read_all')) && (
        <section className="space-y-3">
          <h2 className="text-title-section text-ink">Recorded today</h2>
          <RecordsTable filters={{ from: today, to: today }} />
        </section>
      )}
    </Page>
  )
}

/** From 8 PM until the day is reconciled; the next day too if it was missed. The server decides who and when. */
function ReconcileReminder() {
  const { due } = useClosingDays()
  return due.map((day) => (
    <div
      key={day}
      role="status"
      className="bg-warn-bg border border-warn/30 rounded-md p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
    >
      <div className="flex items-center gap-3">
        <AlertTriangle size={20} className="text-warn flex-shrink-0" />
        <div>
          <p className="text-body-medium text-ink">Reconciliation: {formatDate(day)} is not yet reconciled</p>
          <p className="text-helper-xs text-muted">Count the eggs and the money, then lock the day.</p>
        </div>
      </div>
      <Link to={`/reconciliation?date=${day}`} className="btn-primary w-full sm:w-auto">
        Reconcile the day
      </Link>
    </div>
  ))
}

function FeedLeft() {
  const feed = useQuery({ queryKey: ['feed'], queryFn: feedApi.get })
  return (
    <QueryState query={feed}>
      {(f) => (
        <StatCard
          label="Feed left"
          value={formatFeed(Number(f.stock_kg))}
          helper={`${formatFeed(Number(f.given_today_kg))} given today`}
        />
      )}
    </QueryState>
  )
}

function FarmToday() {
  const { can } = useCan()
  const perCrate = useEggsPerCrate()
  const seesMoney = can('closings:manage')
  const book = useQuery({
    queryKey: ['summary', todayString()],
    queryFn: () => summaryApi.getDailyBook(),
  })
  const money = useQuery({
    queryKey: ['cashbook', 'balances'],
    queryFn: cashbookApi.balances,
    enabled: seesMoney,
  })

  return (
    <>
      <section className="space-y-3">
        <h2 className="text-title-section text-ink">What we have now</h2>
        <div className="stat-grid sm:grid-cols-2">
          <QueryState query={book}>
            {(b) => (
              <StatCard
                label="Eggs we have"
                value={formatEggs(b.closing, perCrate)}
                helper={`${b.closing} eggs`}
                variant="brand"
              />
            )}
          </QueryState>
          {(can('feed:give') || can('expenses:read')) && <FeedLeft />}
        </div>
        {seesMoney && (
          <QueryState query={money}>
            {(m) => (
              <div className="stat-grid sm:grid-cols-3">
                <StatCard label="Physical" value={formatMoney(m.physical)} variant="success" />
                <StatCard label="E-cash" value={formatMoney(m.ecash)} variant="intake" />
                <StatCard label="Total money we have" value={formatMoney(m.total)} variant="brand" />
              </div>
            )}
          </QueryState>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="text-title-section text-ink">Today&apos;s activity</h2>
        <QueryState query={book}>
          {(b) => (
            <>
              <dl className="card p-4 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
                {[
                  ['Eggs added', formatEggs(b.gotten, perCrate)],
                  ['Eggs sold', formatEggs(b.sold, perCrate)],
                  ['Cracked eggs', formatEggs(b.cracked, perCrate)],
                  ['Sales paid', formatMoney(b.revenue)],
                  ['Sales not paid', formatMoney(b.borrowed_amount)],
                  ['Expenses', formatMoney(b.total_expenses)],
                ].map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-helper-xs text-muted">{label}</dt>
                    <dd className="text-body-medium text-ink tabular-nums">{value}</dd>
                  </div>
                ))}
              </dl>
              {b.by_worker.length > 0 && (
                <div className="card p-4">
                  <h3 className="text-label-sm text-ink mb-2">Sales by each person</h3>
                  <ul className="divide-y divide-border text-sm">
                    {b.by_worker.map((w) => (
                      <li key={w.user_id} className="py-2 flex flex-wrap justify-between gap-x-4">
                        <span className="font-medium text-ink">{w.user_name}</span>
                        <span className="text-muted tabular-nums">
                          {formatEggs(w.sold_eggs, perCrate)} · {formatMoney(w.sold_amount)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </QueryState>
      </section>
    </>
  )
}

function FeedGiven({ kg }: { kg: number }) {
  const { data } = useQuery({ queryKey: ['feed'], queryFn: feedApi.get })
  return (
    <StatCard
      label="Feed given"
      value={formatFeed(kg)}
      helper={data && `${formatFeed(Number(data.stock_kg))} left now`}
    />
  )
}

/** A worker's dashboard: everything they entered today. Other days are one choice away. */
function MyWork() {
  const { can } = useCan()
  const perCrate = useEggsPerCrate()
  const [range, setRange] = useState<DateRange>(() => presetRange('today', todayString()))
  const seesOwn = can('events:read_own') || can('events:read_all')
  const filters = { ...range, mine: true }
  const totals = useQuery({
    queryKey: ['records', 'totals', filters],
    queryFn: () => recordsApi.totals(filters),
    enabled: seesOwn,
    ...paged,
  })
  const unpaid = (amount: string | number) => (Number(amount) ? `${formatMoney(amount)} not paid yet` : undefined)

  if (!seesOwn) return can('feed:give') ? <FeedLeft /> : null
  return (
    <>
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-title-section text-ink">My work</h2>
          <DateFilter initial="today" value={range} onChange={setRange} />
        </div>
        <QueryState query={totals}>
          {(t) => (
            <div className="stat-grid sm:grid-cols-3">
              {can('summary:read_own') && (
                <StatCard
                  label="My sales"
                  value={formatMoney(t.sales_paid)}
                  helper={[`${t.sales_count} ${t.sales_count === 1 ? 'sale' : 'sales'}`, unpaid(t.sales_unpaid)]
                    .filter(Boolean)
                    .join(' · ')}
                  variant="success"
                />
              )}
              <StatCard label="Eggs sold" value={formatEggs(t.eggs_sold, perCrate)} variant="success" />
              <StatCard label="Eggs added" value={formatEggs(t.eggs_added, perCrate)} variant="intake" />
              <StatCard label="Cracked eggs" value={formatEggs(t.eggs_cracked, perCrate)} variant="danger" />
              {can('expenses:create') && (
                <StatCard
                  label="My expenses"
                  value={formatMoney(Number(t.expenses_paid) + Number(t.expenses_unpaid))}
                  helper={unpaid(t.expenses_unpaid)}
                  variant="warn"
                />
              )}
              {can('feed:give') && <FeedGiven kg={Number(t.feed_given_kg)} />}
            </div>
          )}
        </QueryState>
      </section>
      <section className="space-y-3">
        <h2 className="text-title-section text-ink">My records</h2>
        <RecordsBrowser range={range} mine />
      </section>
    </>
  )
}
