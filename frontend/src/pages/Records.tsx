import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { reportsApi } from '@/api/reports'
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
import { useEggsPerCrate } from '@/lib/hooks'
import { formatMoney } from '@/lib/money'

export function Records({ totals }: { totals?: boolean }) {
  const { can } = useCan()
  const [range, setRange] = useState<DateRange>({})

  return (
    <Page title="Records">
      {can('reports:read') && (
        <nav aria-label="Records" className="flex gap-6 border-b border-border">
          {[
            ['/records', 'All records'],
            ['/records/totals', 'Totals for each day'],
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
      {totals ? (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <DateFilter value={range} onChange={setRange} />
            <ExportButton icon={<Download size={16} />} download={() => reportsApi.exportCsv(range)} />
          </div>
          <DailyTotals range={range} />
        </>
      ) : (
        <RecordsBrowser range={range}>
          <DateFilter value={range} onChange={setRange} />
        </RecordsBrowser>
      )}
    </Page>
  )
}

function DailyTotals({ range }: { range: DateRange }) {
  const perCrate = useEggsPerCrate()
  const query = useQuery({ queryKey: ['reports', range], queryFn: () => reportsApi.daily(range) })

  return (
    <QueryState query={query}>
      {(days) => {
        const sum = (pick: (day: (typeof days)[number]) => number | string) =>
          days.reduce((total, day) => total + Number(pick(day)), 0)
        return (
          <>
            <div className="stat-grid sm:grid-cols-2 lg:grid-cols-3">
              <StatCard label="Eggs added" value={formatEggs(sum((d) => d.gotten), perCrate)} variant="intake" />
              <StatCard label="Eggs sold" value={formatEggs(sum((d) => d.sold), perCrate)} variant="success" />
              <StatCard label="Cracked eggs" value={formatEggs(sum((d) => d.cracked), perCrate)} variant="danger" />
              <StatCard label="Sales money paid" value={formatMoney(sum((d) => d.revenue))} variant="success" />
              <StatCard label="Expenses" value={formatMoney(sum((d) => d.total_expenses))} variant="danger" />
            </div>
            <DataTable
              data={[...days].reverse()}
              keyFn={(d) => d.business_date}
              emptyMessage="None"
              columns={[
                { key: 'date', header: 'Date', className: 'whitespace-nowrap', render: (d) => <RecordDate day={d.business_date} /> },
                { key: 'opening', header: 'Eggs at start', align: 'right', render: (d) => d.opening },
                { key: 'added', header: 'Added', align: 'right', render: (d) => d.gotten },
                { key: 'sold', header: 'Sold', align: 'right', render: (d) => d.sold },
                { key: 'cracked', header: 'Cracked', align: 'right', render: (d) => d.cracked },
                { key: 'closing', header: 'Eggs at end', align: 'right', render: (d) => d.closing },
                { key: 'sales', header: 'Sales money paid', align: 'right', className: 'whitespace-nowrap', render: (d) => formatMoney(d.revenue) },
                { key: 'expenses', header: 'Expenses', align: 'right', className: 'whitespace-nowrap', render: (d) => formatMoney(d.total_expenses) },
              ]}
            />
          </>
        )
      }}
    </QueryState>
  )
}
