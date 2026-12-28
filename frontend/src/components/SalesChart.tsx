import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { ReportRow } from '@/api/reports'
import { formatDate } from '@/lib/dates'
import { formatMoney } from '@/lib/money'

/** Money from sales beside money spent, one pair of bars for each day, oldest first. */
export default function SalesChart({ days }: { days: ReportRow[] }) {
  const data = days.map((d) => ({
    date: d.business_date,
    Revenue: Number(d.revenue),
    Expenses: Number(d.total_expenses),
  }))
  return (
    <ResponsiveContainer width="100%" height="100%">
      <BarChart data={data}>
        <CartesianGrid strokeDasharray="3 3" stroke="#E4DFD3" />
        <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(5)} tick={{ fontSize: 12, fill: '#777777' }} />
        <YAxis tick={{ fontSize: 12, fill: '#777777' }} />
        <Tooltip labelFormatter={(d) => formatDate(String(d))} formatter={(v) => formatMoney(Number(v))} />
        <Legend />
        <Bar dataKey="Revenue" fill="#2E7D32" radius={[4, 4, 0, 0]} />
        <Bar dataKey="Expenses" fill="#B91C1C" radius={[4, 4, 0, 0]} />
      </BarChart>
    </ResponsiveContainer>
  )
}
