import type { ReactNode } from 'react'
import {
  BookOpen,
  ClipboardCheck,
  ClipboardList,
  Egg,
  EggOff,
  Home,
  PackagePlus,
  Receipt,
  Settings,
  ShoppingCart,
  Users,
  Wheat,
} from 'lucide-react'

export interface NavItem {
  label: string
  to: string
  icon: ReactNode
  /** Any one of these, separated by commas */
  permission: string
  /** Opens a form for daily work */
  isAction?: boolean
}

const icon = { size: 18 }

/** Daily work: the staff menu, and the admin's top bar without Home. */
export const WORKER_NAV_ITEMS: NavItem[] = [
  { label: 'Home', to: '/today', icon: <Home {...icon} />, permission: '' },
  { label: 'Record Sale', to: '/sale', icon: <ShoppingCart {...icon} />, permission: 'events:create', isAction: true },
  { label: 'Add Eggs', to: '/egg-stock/add', icon: <PackagePlus {...icon} />, permission: 'events:create', isAction: true },
  { label: 'Cracked Eggs', to: '/egg-stock/cracked', icon: <EggOff {...icon} />, permission: 'events:create', isAction: true },
  { label: 'Add Expense', to: '/expenses/add', icon: <Receipt {...icon} />, permission: 'expenses:create', isAction: true },
  { label: 'Give Feed', to: '/feed/give', icon: <Wheat {...icon} />, permission: 'feed:give', isAction: true },
]

/** The admin's side menu. */
export const ADMIN_NAV_ITEMS: NavItem[] = [
  { label: 'Today', to: '/today', icon: <Home {...icon} />, permission: '' },
  { label: 'Egg Stock', to: '/egg-stock', icon: <Egg {...icon} />, permission: 'summary:read_all' },
  { label: 'Feed', to: '/feed', icon: <Wheat {...icon} />, permission: 'expenses:read' },
  { label: 'Expenses', to: '/expenses', icon: <Receipt {...icon} />, permission: 'expenses:read' },
  { label: 'Cash Book', to: '/cash-book', icon: <BookOpen {...icon} />, permission: 'closings:manage' },
  { label: 'Reconciliation', to: '/reconciliation', icon: <ClipboardCheck {...icon} />, permission: 'closings:manage' },
  { label: 'Debtors', to: '/debtors', icon: <Users {...icon} />, permission: 'closings:manage' },
  { label: 'Records', to: '/records', icon: <ClipboardList {...icon} />, permission: 'events:read_all,reports:read' },
  { label: 'Settings', to: '/settings', icon: <Settings {...icon} />, permission: '' },
]

/** Staff see their daily work first, then any farm page they were given access to. */
export function staffNavItems(isAllowed: (permission: string) => boolean): NavItem[] {
  const farm = ADMIN_NAV_ITEMS.filter((i) => i.to !== '/today')
  return [...WORKER_NAV_ITEMS, ...farm].filter((i) => isAllowed(i.permission))
}

/** Old addresses, so bookmarks keep working. */
export const REDIRECTS: Record<string, string> = {
  home: '/today',
  dashboard: '/today',
  'end-of-day': '/reconciliation',
  received: '/egg-stock/add',
  cracked: '/egg-stock/cracked',
  expense: '/expenses/add',
  'my-entries': '/today',
  entries: '/records/entries',
  history: '/records',
  'records/totals': '/records',
  'manual-entry': '/settings/balances',
  'beginning-entry': '/settings/balances',
  users: '/settings/users',
}
