import { useState } from 'react'
import { formatFeed, KG_PER_BAG } from '@/lib/feed'
import { TextField } from './Field'

interface FeedQuantityInputProps {
  initialKg?: number
  onChange: (kg: number) => void
  error?: string
}

/** Bags and loose kilograms, typed separately and reported as one total in kg. */
export function FeedQuantityInput({ initialKg = 0, onChange, error }: FeedQuantityInputProps) {
  const startBags = Math.floor(initialKg / KG_PER_BAG)
  const [bags, setBags] = useState(startBags ? String(startBags) : '')
  const [kg, setKg] = useState(() => {
    const rest = Math.round((initialKg - startBags * KG_PER_BAG) * 100) / 100
    return rest ? String(rest) : ''
  })
  const totalOf = (b: string, k: string) =>
    Math.round(((parseInt(b, 10) || 0) * KG_PER_BAG + (parseFloat(k) || 0)) * 100) / 100
  const total = totalOf(bags, kg)

  return (
    <div className="space-y-1.5">
      <div className="grid grid-cols-2 gap-3">
        <TextField
          label={`Bags (${KG_PER_BAG} kg each)`}
          placeholder="0"
          value={bags}
          onChange={(text) => {
            const next = text.replace(/\D/g, '')
            setBags(next)
            onChange(totalOf(next, kg))
          }}
        />
        <TextField
          label="Kilograms (kg)"
          placeholder="0"
          value={kg}
          onChange={(text) => {
            const next = text.replace(/[^\d.]/g, '')
            setKg(next)
            onChange(totalOf(bags, next))
          }}
        />
      </div>
      {error ? (
        <p className="text-helper-xs text-danger">{error}</p>
      ) : (
        <p className="text-helper-xs text-muted">
          = {formatFeed(total)} ({total} kg)
        </p>
      )}
    </div>
  )
}
