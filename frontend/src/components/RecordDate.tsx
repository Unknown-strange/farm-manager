import { formatDate } from '@/lib/dates'
import { useClosingDays } from '@/lib/hooks'

/** The day of a record, marked once that day is reconciled. */
export function RecordDate({ day }: { day: string }) {
  const { reconciled } = useClosingDays()
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      <span className="whitespace-nowrap">{formatDate(day)}</span>
      {reconciled.includes(day) && <span className="badge-sale">Reconciled</span>}
    </span>
  )
}
