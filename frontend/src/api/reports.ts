import { apiClient, downloadCsv } from './client'

export interface ReportRow {
  business_date: string
  opening: number
  gotten: number
  cracked: number
  sold: number
  closing: number
  revenue: string | number
  total_expenses: string | number
  net_margin: string | number
  logged_by: string[]
}

type Range = { from?: string; to?: string }

export const reportsApi = {
  daily: (params: Range) => apiClient.get<ReportRow[]>('/reports', { params }).then((r) => r.data),
  exportCsv: (params: Range) => downloadCsv('/reports/export', params, 'daily_totals.csv'),
}
