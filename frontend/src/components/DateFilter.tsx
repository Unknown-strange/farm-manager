import { useState } from 'react'
import { DatePicker } from './DatePicker'
import { presetRange, todayString, type DatePreset } from '@/lib/dates'

export interface DateRange {
  from?: string
  to?: string
}

type Mode = DatePreset | 'exact' | 'between'

const MODES: { value: Mode; label: string }[] = [
  { value: 'all', label: 'All dates' },
  { value: 'today', label: 'Today' },
  { value: 'week', label: 'This week' },
  { value: 'month', label: 'This month' },
  { value: 'exact', label: 'Exact date' },
  { value: 'between', label: 'Between dates' },
]

/** The one date filter used by Expenses, Cash Book and Records. Starts at "All dates" unless told otherwise. */
export function DateFilter({
  value,
  onChange,
  initial = 'all',
}: {
  value: DateRange
  onChange: (range: DateRange) => void
  initial?: DatePreset
}) {
  const [mode, setMode] = useState<Mode>(initial)
  const today = todayString()

  const changeMode = (next: Mode) => {
    setMode(next)
    if (next === 'exact') onChange({ from: today, to: today })
    else if (next === 'between') onChange({ from: value.from, to: value.to ?? today })
    else onChange(presetRange(next, today))
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <select
        aria-label="Dates to show"
        value={mode}
        onChange={(e) => changeMode(e.target.value as Mode)}
        className="input-base h-[40px] w-auto text-sm"
      >
        {MODES.map((m) => (
          <option key={m.value} value={m.value}>
            {m.label}
          </option>
        ))}
      </select>
      {mode === 'exact' && (
        <DatePicker
          ariaLabel="Date"
          value={value.from ?? today}
          onChange={(day) => day && onChange({ from: day, to: day })}
        />
      )}
      {mode === 'between' && (
        <>
          <DatePicker
            ariaLabel="From"
            label="From"
            value={value.from ?? ''}
            max={value.to}
            onChange={(from) => onChange({ ...value, from: from || undefined })}
          />
          <DatePicker
            ariaLabel="To"
            label="to"
            value={value.to ?? ''}
            min={value.from}
            onChange={(to) => onChange({ ...value, to: to || undefined })}
          />
        </>
      )}
    </div>
  )
}
