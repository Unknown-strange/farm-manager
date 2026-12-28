import { apiClient } from './client'
import type { PaymentMethod } from './cashbook'

export type EggEventType = 'received' | 'sold' | 'cracked'

export interface DebtPayment {
  id: number
  amount: string | number
  payment_method: PaymentMethod
  payment_date: string
  note?: string | null
  created_by_name?: string | null
}

export interface PaymentPayload {
  amount: number
  payment_method: PaymentMethod
  payment_date: string
  note?: string
}

export interface EggEvent {
  id: number
  user_id: number
  user_name?: string | null
  type: EggEventType
  eggs: number
  amount?: string | number | null
  is_borrowed: boolean
  paid: boolean
  payment_method: PaymentMethod
  amount_paid?: string | number | null
  amount_remaining?: string | number | null
  payment_status?: 'paid' | 'partial' | 'unpaid' | null
  note?: string | null
  business_date: string
  payments: DebtPayment[]
}

export interface CreateEventPayload {
  type: EggEventType
  eggs: number
  amount?: number
  is_borrowed?: boolean
  payment_method?: PaymentMethod
  exclude_from_stock?: boolean
  business_date?: string
  note?: string
}

export interface UpdateEventPayload {
  eggs?: number
  amount?: number
  payment_method?: PaymentMethod
  note?: string
}

export const eventsApi = {
  createEvent: (payload: CreateEventPayload, idempotencyKey: string) =>
    apiClient
      .post<EggEvent>('/events', payload, { headers: { 'Idempotency-Key': idempotencyKey } })
      .then((r) => r.data),

  updateEvent: (id: number, payload: UpdateEventPayload) =>
    apiClient.patch<EggEvent>(`/events/${id}`, payload).then((r) => r.data),

  pay: (id: number, payload: PaymentPayload) =>
    apiClient.post<EggEvent>(`/events/${id}/pay`, payload).then((r) => r.data),

  unpay: (id: number) => apiClient.post<EggEvent>(`/events/${id}/unpay`).then((r) => r.data),

  voidEvent: (id: number) => apiClient.post<EggEvent>(`/events/${id}/void`).then((r) => r.data),
}
