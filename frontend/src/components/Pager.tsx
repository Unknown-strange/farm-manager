import { PAGE_SIZE } from '@/lib/hooks'

interface PagerProps {
  offset: number
  count: number
  onChange: (offset: number) => void
}

export function Pager({ offset, count, onChange }: PagerProps) {
  if (count <= PAGE_SIZE) return null
  return (
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-helper-xs text-muted tabular-nums">
        {offset + 1} to {Math.min(offset + PAGE_SIZE, count)} of {count}
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          className="btn-outline"
          disabled={offset === 0}
          onClick={() => onChange(Math.max(0, offset - PAGE_SIZE))}
        >
          Newer
        </button>
        <button
          type="button"
          className="btn-outline"
          disabled={offset + PAGE_SIZE >= count}
          onClick={() => onChange(offset + PAGE_SIZE)}
        >
          Older
        </button>
      </div>
    </div>
  )
}
