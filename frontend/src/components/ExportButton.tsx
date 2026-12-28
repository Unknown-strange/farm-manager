import type { ReactNode } from 'react'
import { useMutation } from '@tanstack/react-query'
import { errorMessage } from '@/api/client'
import { useToast } from './Toast'

export function ExportButton({ icon, download }: { icon: ReactNode; download: () => Promise<void> }) {
  const toast = useToast()
  const { mutate, isPending } = useMutation({
    mutationFn: download,
    onError: (error) => toast(errorMessage(error, 'Could not download the file'), 'error'),
  })
  return (
    <button type="button" className="btn-outline sm:ml-auto" disabled={isPending} onClick={() => mutate()}>
      {icon}
      {isPending ? 'Preparing…' : 'Download'}
    </button>
  )
}
