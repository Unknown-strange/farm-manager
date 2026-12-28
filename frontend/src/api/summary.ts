import { apiClient } from './client'

export interface DailyBook {
  business_date: string
  opening: number
  gotten: number
  cracked: number
  sold: number
  closing: number
  revenue: string | number
  borrowed_amount: string | number
  total_expenses: string | number
  locked: boolean
  by_worker: { user_id: number; user_name: string; sold_eggs: number; sold_amount: string | number }[]
}

export const summaryApi = {
  getDailyBook: (date?: string) =>
    apiClient.get<DailyBook>('/summary', { params: { date } }).then((r) => r.data),
}
