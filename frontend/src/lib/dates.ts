/**
 * Date helpers — all dates are handled in Africa/Accra timezone (GMT+0, no DST).
 */

const TIMEZONE = 'Africa/Accra'

/** Returns today's date as a YYYY-MM-DD string in Africa/Accra */
export const todayString = (): string => {
  return new Intl.DateTimeFormat('en-CA', { timeZone: TIMEZONE }).format(new Date())
}

/** Format a YYYY-MM-DD string for display e.g. "Mon, 3 Nov 2026" */
export const formatDate = (dateStr: string): string => {
  const date = new Date(`${dateStr}T00:00:00Z`)
  return date.toLocaleDateString('en-GH', {
    weekday: 'short',
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: TIMEZONE,
  })
}


export type DatePreset = 'all' | 'today' | 'week' | 'month'

/** The first and last day of a preset, both included. Weeks start on Monday. */
export const presetRange = (preset: DatePreset, today: string): { from?: string; to?: string } => {
  if (preset === 'all') return {}
  if (preset === 'today') return { from: today, to: today }
  if (preset === 'month') return { from: `${today.slice(0, 8)}01`, to: today }
  const day = new Date(`${today}T00:00:00Z`)
  day.setUTCDate(day.getUTCDate() - ((day.getUTCDay() + 6) % 7))
  return { from: day.toISOString().slice(0, 10), to: today }
}
