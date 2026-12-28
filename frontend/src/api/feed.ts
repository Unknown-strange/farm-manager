import { apiClient } from './client'

export interface FeedStatus {
  stock_kg: string | number
  given_today_kg: string | number
}

export const feedApi = {
  get: () => apiClient.get<FeedStatus>('/feed').then((r) => r.data),

  give: (payload: { kg: number; note?: string; business_date?: string }) =>
    apiClient.post<FeedStatus>('/feed/usage', payload).then((r) => r.data),

  cancelGiven: (id: number) =>
    apiClient.post<FeedStatus>(`/feed/usage/${id}/void`).then((r) => r.data),
}
