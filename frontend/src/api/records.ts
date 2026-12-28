import { apiClient } from './client'
import type { PaymentMethod } from './cashbook'

export type RecordKind = 'received' | 'sold' | 'cracked' | 'expense' | 'feed'

export interface FarmRecord {
  kind: RecordKind
  id: number
  business_date: string
  details?: string | null
  eggs?: number | null
  kg?: string | number | null
  amount?: string | number | null
  category?: string | null
  payment_method?: PaymentMethod | null
  is_borrowed: boolean
  paid: boolean
  user_id: number
  user_name: string
}

export interface RecordFilters {
  from?: string
  to?: string
  kind?: RecordKind
  q?: string
  mine?: boolean
}

export interface RecordTotals {
  sales_count: number
  sales_paid: string | number
  sales_unpaid: string | number
  eggs_sold: number
  eggs_added: number
  eggs_cracked: number
  expenses_paid: string | number
  expenses_unpaid: string | number
  feed_given_kg: string | number
}

export const recordsApi = {
  totals: (params: RecordFilters) =>
    apiClient.get<RecordTotals>('/records/totals', { params }).then((r) => r.data),

  list: (params: RecordFilters & { offset: number; limit: number }) =>
    apiClient.get<{ items: FarmRecord[]; count: number }>('/records', { params }).then((r) => r.data),
}
