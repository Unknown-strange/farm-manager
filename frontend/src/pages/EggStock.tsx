import { useQuery } from '@tanstack/react-query'
import { EggOff, PackagePlus } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { summaryApi } from '@/api/summary'
import { useCan } from '@/auth/useCan'
import { EggForm } from '@/components/EggForm'
import { Page } from '@/components/Page'
import { QueryState } from '@/components/QueryState'
import { RecordsTable } from '@/components/RecordsTable'
import { StatCard } from '@/components/StatCard'
import { todayString } from '@/lib/dates'
import { formatEggs } from '@/lib/eggs'
import { useEggsPerCrate } from '@/lib/hooks'

const TITLES = { received: 'Add Eggs', cracked: 'Cracked Eggs' }

/** The form pages show only the form; stock and records are on Egg Stock, and on Home for staff. */
export function EggStock({ form }: { form?: 'received' | 'cracked' }) {
  if (!form) return <EggStockOverview />
  return (
    <Page title={TITLES[form]} narrow>
      <EggForm key={form} type={form} />
    </Page>
  )
}

function EggStockOverview() {
  const { can } = useCan()
  const perCrate = useEggsPerCrate()
  const book = useQuery({
    queryKey: ['summary', todayString()],
    queryFn: () => summaryApi.getDailyBook(),
  })

  return (
    <Page
      title="Egg Stock"
      right={
        can('events:create') && (
          <>
            <NavLink to="/egg-stock/add" className="btn-primary">
              <PackagePlus size={16} />
              Add Eggs
            </NavLink>
            <NavLink to="/egg-stock/cracked" className="btn-outline">
              <EggOff size={16} />
              Cracked Eggs
            </NavLink>
          </>
        )
      }
    >
      <QueryState query={book}>
        {(b) => (
          <div className="stat-grid sm:grid-cols-2 lg:grid-cols-4">
            <StatCard
              label="Eggs we have"
              value={formatEggs(b.closing, perCrate)}
              helper={`${b.closing} eggs`}
              variant="brand"
            />
            <StatCard label="Eggs added today" value={formatEggs(b.gotten, perCrate)} variant="intake" />
            <StatCard label="Sold today" value={formatEggs(b.sold, perCrate)} variant="success" />
            <StatCard label="Cracked today" value={formatEggs(b.cracked, perCrate)} variant="danger" />
          </div>
        )}
      </QueryState>
      {can('events:read_own') || can('events:read_all') ? (
        <section className="space-y-3">
          <h2 className="text-title-section text-ink">Eggs added</h2>
          <RecordsTable filters={{ kind: 'received' }} />
          <h2 className="text-title-section text-ink pt-3">Cracked eggs</h2>
          <RecordsTable filters={{ kind: 'cracked' }} />
        </section>
      ) : null}
    </Page>
  )
}
