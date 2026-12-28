import { apiClient } from './client'
import type { EggEvent } from './events'
import type { Expense } from './expenses'

export type DebtStatus = 'unpaid' | 'paid' | 'all'

export interface Debts {
  debtors: EggEvent[]
  creditors: Expense[]
  debtors_owed: string | number
  creditors_owed: string | number
}

export const debtsApi = {
  list: (status: DebtStatus) =>
    apiClient.get<Debts>('/debts', { params: { status } }).then((r) => r.data),
}
