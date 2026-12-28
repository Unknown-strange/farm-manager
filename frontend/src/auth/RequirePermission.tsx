import { Navigate } from 'react-router-dom'
import { useCan } from './useCan'
import { type ReactNode } from 'react'

export function RequirePermission({ permission, children }: { permission: string; children: ReactNode }) {
  return useCan(permission) ? <>{children}</> : <Navigate to="/forbidden" replace />
}
