import { type ReactNode } from 'react'
import { Loader2 } from 'lucide-react'

interface Column<T> {
  key: string
  header: string
  render: (row: T) => ReactNode
  align?: 'left' | 'right' | 'center'
  className?: string
}

interface DataTableProps<T> {
  columns: Column<T>[]
  data: T[]
  isLoading?: boolean
  emptyMessage?: string
  rowClassName?: (row: T) => string
  keyFn: (row: T) => string
}

export function DataTable<T>({
  columns,
  data,
  isLoading,
  emptyMessage = 'None',
  rowClassName,
  keyFn,
}: DataTableProps<T>) {
  return (
    <div className="card overflow-hidden">
      <div className="table-box overflow-x-auto">
        {/* In a narrow space each row becomes a small card (see .stack-table); roles keep it a table for screen readers */}
        <table role="table" className="stack-table w-full border-collapse">
          <thead role="rowgroup">
            <tr role="row">
              {columns.map((col) => (
                <th
                  role="columnheader"
                  key={col.key}
                  className={`th ${col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left'} ${col.className ?? ''}`}
                >
                  {col.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody role="rowgroup">
            {isLoading ? (
              <tr>
                <td colSpan={columns.length} className="td text-center py-12">
                  <Loader2 size={20} className="animate-spin text-brand mx-auto" />
                </td>
              </tr>
            ) : data.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="td text-center py-12 text-muted">
                  {emptyMessage}
                </td>
              </tr>
            ) : (
              data.map((row) => (
                <tr
                  role="row"
                  key={keyFn(row)}
                  className={`hover:bg-[#FCFBF8] transition-colors ${rowClassName?.(row) ?? ''}`}
                >
                  {columns.map((col) => (
                    <td
                      role="cell"
                      key={col.key}
                      data-label={col.header}
                      className={`td tabular-nums ${col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : ''} ${col.className ?? ''}`}
                    >
                      {col.render(row)}
                    </td>
                  ))}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}

