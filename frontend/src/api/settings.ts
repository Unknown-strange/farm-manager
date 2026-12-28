import { apiClient } from './client'

export interface Settings {
  eggs_per_crate: number
  currency: string
  beginning_money?: string | number | null
}

export interface UpdateSettingsPayload {
  eggs_per_crate?: number
  currency?: string
  target_present_eggs?: number
  beginning_money?: number
  target_present_feed_kg?: number
}

export const settingsApi = {
  getSettings: () => apiClient.get<Settings>('/settings').then((r) => r.data),

  updateSettings: (payload: UpdateSettingsPayload) =>
    apiClient.patch<Settings>('/settings', payload).then((r) => r.data),
}
