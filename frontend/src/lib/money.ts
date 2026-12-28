/**
 * Currency formatting utilities for Ghana Cedi (GH₵).
 * All monetary values are stored as numbers (GHS, 2 decimal precision).
 */

/** Format an amount as Ghana Cedis e.g. "GH₵ 1,250.00". The API sends amounts as text. */
export const formatMoney = (amount: number | string | null | undefined): string =>
  `GH₵ ${Number(amount ?? 0).toLocaleString('en-GH', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`
