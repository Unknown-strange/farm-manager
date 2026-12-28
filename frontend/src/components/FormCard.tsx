import type { FormEvent, ReactNode } from 'react'
import { CheckCircle, Loader2 } from 'lucide-react'

interface FormCardProps {
  title: string
  hint?: string
  submitLabel: string
  isSaving: boolean
  onSubmit: () => void
  /** Without a card around it, for use inside a pop-up window */
  bare?: boolean
  children: ReactNode
}

export function FormCard({ title, hint, submitLabel, isSaving, onSubmit, bare, children }: FormCardProps) {
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (!isSaving) onSubmit()
  }
  return (
    <form
      onSubmit={submit}
      noValidate
      aria-label={title}
      className={bare ? 'space-y-5' : 'card p-4 sm:p-6 space-y-5 max-w-form mx-auto'}
    >
      {!bare && (
        <div>
          <h2 className="text-title-section text-ink">{title}</h2>
          {hint && <p className="text-helper-xs text-muted">{hint}</p>}
        </div>
      )}
      {children}
      <button type="submit" disabled={isSaving} className="btn-primary w-full">
        {isSaving ? <Loader2 size={16} className="animate-spin" /> : <CheckCircle size={16} />}
        {isSaving ? 'Saving…' : submitLabel}
      </button>
    </form>
  )
}
