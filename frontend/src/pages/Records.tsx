import { lazy, Suspense, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { Link, NavLink, useSearchParams } from 'react-router-dom'
import { recordsApi } from '@/api/records'
import { reportsApi, type ReportRow } from '@/api/reports'
import { useCan } from '@/auth/useCan'
import { RecordDate } from '@/components/RecordDate'
import { DataTable } from '@/components/DataTable'
import { DateFilter, type DateRange } from '@/components/DateFilter'
import { ExportButton } from '@/components/ExportButton'
import { Page } from '@/components/Page'
import { QueryState } from '@/components/QueryState'
import { RecordsBrowser } from '@/components/RecordsBrowser'
import { StatCard } from '@/components/StatCard'
import { formatEggs } from '@/lib/eggs'
import { paged, useEggsPerCrate } from '@/lib/hooks'
import { formatMoney } from '@/lib/money'

// Only this page draws a chart, so nobody else waits for the chart code
const SalesChart = lazy(() => import('@/components/SalesChart'))

export function Records({ entries }: { entries?: boolean }) {
  const { can } = useCan()
  // The daily record links to the entries of one day
  const [params] = useSearchParams()
  const day = params.get('date') ?? undefined
  const [range, setRange] = useState<DateRange>({ from: day, to: day })
  const showEntries = entries || !can('reports:read')

  return (
    <Page title="Records">
      {can('reports:read') && can('events:read_all') && (
        <nav aria-label="Records" className="flex gap-6 border-b border-border">
          {[
            ['/records', 'Daily record'],
            ['/records/entries', 'All entries'],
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
      )}
      {showEntries ? (
        <>
          <DateFilter initial={day ? 'exact' : 'all'} value={range} onChange={setRange} />
          <EntryTotals range={range} />
          <RecordsBrowser range={range} />
        </>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <DateFilter value={range} onChange={setRange} />
            <ExportButton icon={<Download size={16} />} download={() => reportsApi.exportCsv(range)} />
          </div>
          <DailyRecord range={range} />
        </>
      )}
    </Page>
  )
}

function DailyRecord({ range }: { range: DateRange }) {
  const perCrate = useEggsPerCrate()
  const { can } = useCan()
  const query = useQuery({ queryKey: ['reports', range], queryFn: () => reportsApi.daily(range) })
  // Breaks only between crates and eggs, never inside them
  const eggs = (n: number) => {
    const [crates, loose] = formatEggs(n, perCrate).split(' + ')
    return (
      <>
        <span className="whitespace-nowrap">{crates}</span> <span className="whitespace-nowrap">+ {loose}</span>
      </>
    )
  }

  return (
    <QueryState query={query}>
      {(days) => {
        const sum = (pick: (day: ReportRow) => number | string) =>
          days.reduce((total, day) => total + Number(pick(day)), 0)
        return (
          <>
            <TotalCards
              gained={sum((d) => d.revenue)}
              gotten={sum((d) => d.gotten)}
              cracked={sum((d) => d.cracked)}
              sold={sum((d) => d.sold)}
              spent={sum((d) => d.total_expenses)}
            />
            <DataTable
              data={[...days].reverse()}
              keyFn={(d) => d.business_date}
              emptyMessage="None"
              columns={[
                {
                  key: 'date',
                  header: 'Date',
                  render: (d) =>
                    can('events:read_all') ? (
                      <Link to={`/records/entries?date=${d.business_date}`} className="font-semibold text-brand hover:underline">
                        <RecordDate day={d.business_date} />
                      </Link>
                    ) : (
                      <RecordDate day={d.business_date} />
                    ),
                },
                { key: 'by', header: 'Logged by', render: (d) => d.logged_by.join(', ') },
                { key: 'opening', header: 'Opening', render: (d) => eggs(d.opening) },
                { key: 'gotten', header: 'Gotten', className: 'text-intake', render: (d) => eggs(d.gotten) },
                { key: 'cracked', header: 'Cracked', className: 'text-danger', render: (d) => eggs(d.cracked) },
                { key: 'sold', header: 'Sold', className: 'text-success', render: (d) => eggs(d.sold) },
                { key: 'closing', header: 'Closing', className: 'font-semibold', render: (d) => eggs(d.closing) },
                { key: 'revenue', header: 'Revenue', align: 'right', className: 'whitespace-nowrap text-success', render: (d) => formatMoney(d.revenue) },
                { key: 'expenses', header: 'Expenses', align: 'right', className: 'whitespace-nowrap text-danger', render: (d) => formatMoney(d.total_expenses) },
                { key: 'net', header: 'Net cash', align: 'right', className: 'whitespace-nowrap font-semibold', render: (d) => formatMoney(d.net_margin) },
              ]}
            />
            {days.length > 0 && (
              <section className="card p-4 space-y-3">
                <h2 className="text-title-section text-ink">Sales money and expenses</h2>
                <div className="h-72">
                  <Suspense fallback={<p className="text-muted">Loading…</p>}>
                    <SalesChart days={days} />
                  </Suspense>
                </div>
              </section>
            )}
          </>
        )
      }}
    </QueryState>
  )
}

function EntryTotals({ range }: { range: DateRange }) {
  const query = useQuery({
    queryKey: ['records', 'totals', range],
    queryFn: () => recordsApi.totals(range),
    ...paged,
  })
  return (
    <QueryState query={query}>
      {(t) => (
        <TotalCards
          gained={Number(t.sales_paid)}
          gotten={t.eggs_added}
          cracked={t.eggs_cracked}
          sold={t.eggs_sold}
          spent={Number(t.expenses_paid) + Number(t.expenses_unpaid)}
        />
      )}
    </QueryState>
  )
}

function TotalCards(t: { gained: number; gotten: number; cracked: number; sold: number; spent: number }) {
  const perCrate = useEggsPerCrate()
  return (
    <div className="stat-grid sm:grid-cols-2 lg:grid-cols-5">
      <StatCard label="Eggs gotten" value={formatEggs(t.gotten, perCrate)} variant="intake" />
      <StatCard label="Cracked eggs" value={formatEggs(t.cracked, perCrate)} variant="danger" />
      <StatCard label="Eggs sold" value={formatEggs(t.sold, perCrate)} variant="success" />
      <StatCard label="Money gained" value={formatMoney(t.gained)} variant="success" />
      <StatCard label="Money spent" value={formatMoney(t.spent)} variant="danger" />
    </div>
  )
}
