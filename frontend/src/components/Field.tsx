import { useId, type ReactNode } from 'react'
import type { PaymentMethod } from '@/api/cashbook'
import { useAuth } from '@/auth/AuthContext'
import { todayString } from '@/lib/dates'

interface TextFieldProps {
  label: string
  value: string
  onChange: (value: string) => void
  hint?: string
  error?: string
  placeholder?: string
  type?: 'text' | 'date'
  max?: string
  disabled?: boolean
}

export function TextField({ label, value, onChange, hint, error, type = 'text', ...rest }: TextFieldProps) {
  const id = useId()
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-label-sm text-ink">
        {label}
      </label>
      <input
        id={id}
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={Boolean(error)}
        className={`input-base ${error ? 'border-danger' : ''}`}
        {...rest}
      />
      {error ? (
        <p className="text-helper-xs text-danger">{error}</p>
      ) : (
        hint && <p className="text-helper-xs text-muted">{hint}</p>
      )}
    </div>
  )
}

/** The day an entry belongs to; never in the future. Only the admin can change it, and the server checks that too. */
export function DateField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const { user } = useAuth()
  const isAdmin = user?.role === 'admin'
  return (
    <TextField
      label="Date"
      type="date"
      max={todayString()}
      disabled={!isAdmin}
      hint={isAdmin ? undefined : 'Always today. Only the admin can change the date.'}
      value={isAdmin ? value : todayString()}
      onChange={(day) => onChange(day || todayString())}
    />
  )
}

interface ChoiceProps<T extends string> {
  label: string
  value: T
  options: { value: T; label: string; icon?: ReactNode }[]
  onChange: (value: T) => void
}

/** A few options side by side, one of them chosen. */
export function Choice<T extends string>({ label, value, options, onChange }: ChoiceProps<T>) {
  return (
    <fieldset>
      <legend className="block text-label-sm text-ink mb-1.5">{label}</legend>
      <div className="grid grid-cols-2 gap-2">
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            aria-pressed={option.value === value}
            onClick={() => onChange(option.value)}
            className={`flex items-center justify-center gap-2 min-h-[42px] px-3 rounded text-sm font-medium border transition-colors ${
              option.value === value
                ? 'bg-brand-tint border-brand text-brand'
                : 'bg-card border-border text-muted hover:text-ink'
            }`}
          >
            {option.icon}
            {option.label}
          </button>
        ))}
      </div>
    </fieldset>
  )
}

export function MethodChoice({
  label = 'Physical or E-cash?',
  value,
  onChange,
}: {
  label?: string
  value: PaymentMethod
  onChange: (value: PaymentMethod) => void
}) {
  return (
    <Choice
      label={label}
      value={value}
      onChange={onChange}
      options={[
        { value: 'physical', label: 'Physical' },
        { value: 'ecash', label: 'E-cash' },
      ]}
    />
  )
}
