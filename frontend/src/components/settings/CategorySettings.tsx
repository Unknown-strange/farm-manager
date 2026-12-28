import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { expensesApi } from '@/api/expenses'
import { TextField } from '@/components/Field'
import { FormCard } from '@/components/FormCard'
import { QueryState } from '@/components/QueryState'
import { useSave } from '@/lib/hooks'

export function CategorySettings() {
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const query = useQuery({ queryKey: ['expense-categories'], queryFn: expensesApi.categories })
  const add = useSave(expensesApi.addCategory, (c) => `${c.name} added`, () => setName(''))
  const toggle = useSave(
    ({ slug, active }: { slug: string; active: boolean }) => expensesApi.setCategoryActive(slug, active),
    (c) => (c.is_active ? `${c.name} is back in the list` : `${c.name} hidden`),
  )

  return (
    <div className="space-y-5">
      <FormCard
        title="Add an expense category"
        submitLabel="Add category"
        isSaving={add.isPending}
        onSubmit={() => {
          setError(name.trim() ? '' : 'Enter a name')
          if (name.trim()) add.mutate(name.trim())
        }}
      >
        <TextField label="Name" placeholder="e.g. Medicine" value={name} onChange={setName} error={error} />
      </FormCard>
      <QueryState query={query}>
        {(categories) => (
          <ul className="card max-w-form mx-auto divide-y divide-border">
            {categories.map((c) => (
              <li key={c.slug} className="px-4 py-3 flex items-center justify-between gap-3">
                <span className={c.is_active ? 'text-ink' : 'text-muted'}>
                  {c.name}
                  {!c.is_active && ' (hidden)'}
                </span>
                {c.slug !== 'feed' && (
                  <button
                    type="button"
                    className="btn-outline"
                    disabled={toggle.isPending}
                    onClick={() => toggle.mutate({ slug: c.slug, active: !c.is_active })}
                  >
                    {c.is_active ? 'Hide' : 'Show again'}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </QueryState>
      <p className="text-helper-xs text-muted text-center">
        Hidden categories stay on old expenses and in all totals.
      </p>
    </div>
  )
}
