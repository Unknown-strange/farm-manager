import { apiClient, downloadCsv } from './client'
import type { PaymentMethod } from './cashbook'
import type { DebtPayment, PaymentPayload } from './events'

export interface ExpenseCategory {
  slug: string
  name: string
  is_active: boolean
}

export interface Expense {
  id: number
  category: string
  name: string
  quantity?: string | null
  feed_kg?: string | number | null
  amount: string | number
  is_borrowed: boolean
  paid: boolean
  payment_method: PaymentMethod
  amount_paid?: string | number | null
  amount_remaining?: string | number | null
  payment_status?: 'paid' | 'partial' | 'unpaid' | null
  business_date: string
  created_by_name?: string | null
  payments: DebtPayment[]
}

export interface ExpensePage {
  items: Expense[]
  count: number
  total: string | number
  paid: string | number
  unpaid: string | number
  by_category: Record<string, string | number>
}

export interface ExpensePayload {
  category: string
  name?: string
  quantity?: string
  feed_kg?: number
  amount: number
  payment_method: PaymentMethod
  is_borrowed?: boolean
  business_date?: string
}

export interface CreateExpenseResponse {
  id: number
  undo_until: string
}

export interface ExpenseFilters {
  from?: string
  to?: string
  category?: string
  status?: 'paid' | 'unpaid'
}

export const expensesApi = {
  list: (params: ExpenseFilters & { offset: number; limit: number }) =>
    apiClient.get<ExpensePage>('/expenses', { params }).then((r) => r.data),

  exportCsv: (params: ExpenseFilters) => downloadCsv('/expenses/export', params, 'expenses.csv'),

  create: (payload: ExpensePayload) =>
    apiClient.post<CreateExpenseResponse>('/expenses', payload).then((r) => r.data),

  update: (id: number, payload: Partial<ExpensePayload>) =>
    apiClient.patch<Expense>(`/expenses/${id}`, payload).then((r) => r.data),

  undo: (id: number) => apiClient.post(`/expenses/${id}/undo`).then((r) => r.data),

  voidExpense: (id: number) => apiClient.post<Expense>(`/expenses/${id}/void`).then((r) => r.data),

  pay: (id: number, payload: PaymentPayload) =>
    apiClient.post<Expense>(`/expenses/${id}/pay`, payload).then((r) => r.data),

  unpay: (id: number) => apiClient.post<Expense>(`/expenses/${id}/unpay`).then((r) => r.data),

  categories: () => apiClient.get<ExpenseCategory[]>('/expense-categories').then((r) => r.data),

  addCategory: (name: string) =>
    apiClient.post<ExpenseCategory>('/expense-categories', { name }).then((r) => r.data),

  setCategoryActive: (slug: string, is_active: boolean) =>
    apiClient
      .patch<ExpenseCategory>(`/expense-categories/${encodeURIComponent(slug)}`, { is_active })
      .then((r) => r.data),
}
