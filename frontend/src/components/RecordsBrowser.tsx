import { useDeferredValue, useState, type ReactNode } from 'react'
import type { RecordKind } from '@/api/records'
import { RECORD_LABEL } from '@/lib/labels'
import type { DateRange } from './DateFilter'
import { RecordsTable } from './RecordsTable'

/** The records list with its type filter and search. `children` go in front of the filters. */
export function RecordsBrowser({ range, mine, children }: { range: DateRange; mine?: boolean; children?: ReactNode }) {
  const [kind, setKind] = useState<RecordKind | ''>('')
  const [search, setSearch] = useState('')
  const q = useDeferredValue(search.trim())
  const filters = { ...range, mine, kind: kind || undefined, q: q || undefined }

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        {children}
        <select
          aria-label="Type of record"
          value={kind}
          onChange={(e) => setKind(e.target.value as RecordKind | '')}
          className="input-base h-[40px] w-auto text-sm"
        >
          <option value="">All types</option>
          {Object.entries(RECORD_LABEL).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <input
          type="search"
          aria-label="Search names and notes"
          placeholder="Search names and notes"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="input-base h-[40px] w-full sm:w-56 text-sm"
        />
      </div>
      <RecordsTable key={JSON.stringify(filters)} filters={filters} />
    </>
  )
}
