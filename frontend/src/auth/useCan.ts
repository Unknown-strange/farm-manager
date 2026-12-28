import { useAuth } from './AuthContext'

export function useCan(): { can: (permission: string) => boolean }
export function useCan(permission: string): boolean
/** Checks permissions. Several separated by commas means any one of them; none means everybody. */
export function useCan(permission?: string): { can: (permission: string) => boolean } | boolean {
  const { permissions } = useAuth()

  const can = (perm: string): boolean =>
    !perm || permissions.includes('*') || perm.split(',').some((p) => permissions.includes(p))

  return typeof permission === 'string' ? can(permission) : { can }
}
