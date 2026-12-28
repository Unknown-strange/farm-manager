import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { errorMessage } from '@/api/client'
import { closingsApi } from '@/api/closings'
import { expensesApi } from '@/api/expenses'
import { settingsApi } from '@/api/settings'
import { useCan } from '@/auth/useCan'
import { useToast } from '@/components/Toast'

/**
 * Saves something, says how it went, then refreshes everything on screen:
 * one entry can change eggs, money, feed, debts and records together.
 */
export function useSave<Args = void, Result = unknown>(
  save: (args: Args) => Promise<Result>,
  success: string | ((result: Result, args: Args) => string),
  onDone?: (result: Result, args: Args) => void,
) {
  const toast = useToast()
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: save,
    onSuccess: (result, args) => {
      toast(typeof success === 'string' ? success : success(result, args), 'success')
      queryClient.invalidateQueries()
      onDone?.(result, args)
    },
    onError: (error) => toast(errorMessage(error), 'error'),
  })
}

export function useEggsPerCrate(): number {
  const { data } = useQuery({ queryKey: ['settings'], queryFn: settingsApi.getSettings })
  return data?.eggs_per_crate ?? 30
}

/** Reconciled days and the ones to remind about. Asks again now and then, so the evening reminder shows by itself. */
export function useClosingDays() {
  const { data } = useQuery({ queryKey: ['closing-days'], queryFn: closingsApi.days, refetchInterval: 5 * 60_000 })
  return { reconciled: data?.reconciled ?? [], due: data?.due ?? [] }
}

export function useCategories() {
  const { can } = useCan()
  const query = useQuery({
    queryKey: ['expense-categories'],
    queryFn: expensesApi.categories,
    enabled: can('expenses:create') || can('expenses:read'),
  })
  const categories = query.data ?? []
  return {
    categories,
    nameOf: (slug: string) =>
      categories.find((c) => c.slug === slug)?.name ?? slug.charAt(0).toUpperCase() + slug.slice(1),
  }
}

/** Options for a paged list: the old page stays visible while the next one loads. */
export const paged = { placeholderData: keepPreviousData }
export const PAGE_SIZE = 50
