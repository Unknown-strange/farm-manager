import type { ReactNode } from 'react'
import { Loader2 } from 'lucide-react'

interface QueryStateProps<T> {
  query: { data: T | undefined; isError: boolean; isFetching: boolean; refetch: () => unknown }
  children: (data: T) => ReactNode
}

/** Shows "Loading" or "Could not load" so that an empty list always really means none. */
export function QueryState<T>({ query, children }: QueryStateProps<T>) {
  if (query.isError) {
    return (
      <div role="alert" className="card p-6 text-center space-y-3">
        <p className="text-body-default text-danger">Could not load this.</p>
        <button
          type="button"
          className="btn-outline mx-auto"
          disabled={query.isFetching}
          onClick={() => query.refetch()}
        >
          {query.isFetching ? 'Trying…' : 'Try again'}
        </button>
      </div>
    )
  }
  if (query.data === undefined) {
    return (
      <div role="status" className="card p-6 flex items-center justify-center gap-2 text-muted">
        <Loader2 size={18} className="animate-spin text-brand" />
        Loading…
      </div>
    )
  }
  return <>{children(query.data)}</>
}
