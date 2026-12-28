import { apiClient, downloadCsv } from './client'

export type PaymentMethod = 'physical' | 'ecash'
export type MovementKind = 'owner_in' | 'owner_out' | 'other_income' | 'transfer'

export interface CashBalances {
  physical: string | number
  ecash: string | number
  total: string | number
}

export interface CashBookLine {
  date: string
  kind: string
  ref_id?: number | null
  details?: string | null
  method: PaymentMethod
  amount: string | number
  balance: string | number
  user_name?: string | null
}

export interface CashBook {
  balances: CashBalances
  opening: string | number
  money_in: string | number
  money_out: string | number
  closing: string | number
  lines: CashBookLine[]
  count: number
}

export interface CashBookFilters {
  from?: string
  to?: string
  method?: PaymentMethod
}

export interface MovementPayload {
  kind: MovementKind
  method: PaymentMethod
  amount: number
  note?: string
  business_date?: string
}

export const cashbookApi = {
  get: (params: CashBookFilters & { offset: number; limit: number }) =>
    apiClient.get<CashBook>('/cashbook', { params }).then((r) => r.data),

  balances: () => apiClient.get<CashBalances>('/cashbook/balances').then((r) => r.data),

  exportCsv: (params: CashBookFilters) => downloadCsv('/cashbook/export', params, 'cash_book.csv'),

  addMovement: (payload: MovementPayload) =>
    apiClient.post<CashBalances>('/cashbook/movements', payload).then((r) => r.data),

  voidMovement: (id: number) =>
    apiClient.post<CashBalances>(`/cashbook/movements/${id}/void`).then((r) => r.data),

  correct: (payload: { physical: number; ecash: number }) =>
    apiClient.post<CashBalances>('/cashbook/count', payload).then((r) => r.data),
}
