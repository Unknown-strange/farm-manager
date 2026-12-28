import type { PaymentMethod } from '@/api/cashbook'
import type { FarmRecord, RecordKind } from '@/api/records'

export const METHOD_LABEL: Record<PaymentMethod, string> = { physical: 'Physical', ecash: 'E-cash' }

export const RECORD_LABEL: Record<RecordKind, string> = {
  received: 'Eggs added',
  sold: 'Sale',
  cracked: 'Cracked eggs',
  expense: 'Expense',
  feed: 'Feed given',
}

export const recordLabel = (r: Pick<FarmRecord, 'kind' | 'eggs' | 'is_borrowed'>): string => {
  if (r.kind === 'sold' && r.is_borrowed) return r.eggs ? 'Sale on credit' : 'Money lent'
  return RECORD_LABEL[r.kind]
}

export const CASH_LABEL: Record<string, string> = {
  sale: 'Sale',
  sale_payment: 'Debtor paid',
  expense: 'Expense',
  expense_payment: 'Paid creditor',
  money_lent: 'Money lent',
  owner_in: 'Owner put in',
  owner_out: 'Owner took out',
  other_income: 'Other income',
  transfer: 'Moved',
  correction: 'Correction',
  day_correction: 'Old day correction',
}
