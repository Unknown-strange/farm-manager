import type { ReactNode } from 'react'
import { TopBar } from '@/components/layout/TopBar'

interface PageProps {
  title: string
  right?: ReactNode
  narrow?: boolean
  children: ReactNode
}

/** Title bar plus the scrolling content area every page uses. */
export function Page({ title, right, narrow, children }: PageProps) {
  return (
    <>
      <TopBar title={title} right={right} />
      <div className="flex-1 overflow-y-auto p-4 sm:p-6 lg:p-8 pb-24 lg:pb-8">
        <div className={`${narrow ? 'max-w-form' : 'max-w-content'} mx-auto space-y-5 sm:space-y-6`}>
          {children}
        </div>
      </div>
    </>
  )
}
