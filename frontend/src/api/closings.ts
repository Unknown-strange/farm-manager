import { apiClient } from './client'

export interface DailyClosing {
  business_date: string
  closing_eggs?: number | null
  counted_eggs?: number | null
  counted_physical?: string | number | null
  counted_ecash?: string | number | null
  expected_physical: string | number
  expected_ecash: string | number
  locked: boolean
}

export interface CloseDayPayload {
  counted_eggs: number
  counted_physical: number
  counted_ecash: number
}

export interface ClosingDays {
  reconciled: string[]
  due: string[]
}

export const closingsApi = {
  days: () => apiClient.get<ClosingDays>('/closings').then((r) => r.data),

  getClosing: (date: string) =>
    apiClient.get<DailyClosing>(`/closings/${date}`).then((r) => r.data),

  closeDay: (date: string, payload: CloseDayPayload) =>
    apiClient.post<DailyClosing>(`/closings/${date}`, payload).then((r) => r.data),

  unlockDay: (date: string) =>
    apiClient.post<DailyClosing>(`/closings/${date}/unlock`).then((r) => r.data),
}
