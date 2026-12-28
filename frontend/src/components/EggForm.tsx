import { useState } from 'react'
import { eventsApi } from '@/api/events'
import { todayString } from '@/lib/dates'
import { formatEggs } from '@/lib/eggs'
import { useEggsPerCrate, useSave } from '@/lib/hooks'
import { EggQuantityInput } from './EggQuantityInput'
import { DateField, TextField } from './Field'
import { FormCard } from './FormCard'

const TEXT = {
  received: {
    title: 'Add Eggs',
    hint: 'The eggs collected. They are added to the eggs we have.',
    note: 'e.g. Morning collection, Pen B',
    saved: 'added',
  },
  cracked: {
    title: 'Cracked Eggs',
    hint: 'Keeps count of cracked eggs. The eggs we have does not change.',
    note: 'e.g. Tray fell',
    saved: 'recorded as cracked',
  },
}

export function EggForm({ type }: { type: 'received' | 'cracked' }) {
  const perCrate = useEggsPerCrate()
  const [eggs, setEggs] = useState(0)
  const [note, setNote] = useState('')
  const [day, setDay] = useState(todayString)
  const [error, setError] = useState('')
  const [key, setKey] = useState(() => crypto.randomUUID())
  const text = TEXT[type]

  const save = useSave(
    () =>
      eventsApi.createEvent(
        { type, eggs, note: note.trim() || undefined, business_date: day },
        key,
      ),
    () => `${formatEggs(eggs, perCrate)} ${text.saved}`,
    () => {
      setEggs(0)
      setNote('')
      setKey(crypto.randomUUID())
    },
  )

  return (
    <FormCard
      title={text.title}
      hint={text.hint}
      submitLabel="Save"
      isSaving={save.isPending}
      onSubmit={() => {
        setError(eggs > 0 ? '' : 'Enter how many eggs')
        if (eggs > 0) save.mutate()
      }}
    >
      <DateField value={day} onChange={setDay} />
      <EggQuantityInput value={eggs} onChange={setEggs} perCrate={perCrate} error={error} />
      <TextField label="Note (optional)" placeholder={text.note} value={note} onChange={setNote} />
    </FormCard>
  )
}
