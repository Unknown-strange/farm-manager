import { type ReactNode, createContext, useContext, useState, useEffect } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import { Sidebar } from './Sidebar'
import { ADMIN_NAV_ITEMS, staffNavItems } from './navItems'
import { useAuth } from '@/auth/AuthContext'
import { useCan } from '@/auth/useCan'

interface MobileMenuContextValue {
  mobileOpen: boolean
  setMobileOpen: (open: boolean) => void
  toggleMobileMenu: () => void
}

const MobileMenuContext = createContext<MobileMenuContextValue>({
  mobileOpen: false,
  setMobileOpen: () => {},
  toggleMobileMenu: () => {},
})

export function useMobileMenu() {
  return useContext(MobileMenuContext)
}

interface AppShellProps {
  children: ReactNode
}

export function AppShell({ children }: AppShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const location = useLocation()
  const { user } = useAuth()
  const { can } = useCan()
  const isAdmin = user?.role === 'admin'

  // Close mobile drawer automatically on route change
  useEffect(() => {
    setMobileOpen(false)
  }, [location.pathname, location.search])

  // What fits; the menu button has the rest. For staff that is Home and all five daily jobs
  const bottomNavItems = (isAdmin ? ADMIN_NAV_ITEMS.filter((i) => can(i.permission)) : staffNavItems(can)).slice(
    0,
    isAdmin ? 5 : 6,
  )

  return (
    <MobileMenuContext.Provider
      value={{
        mobileOpen,
        setMobileOpen,
        toggleMobileMenu: () => setMobileOpen((prev) => !prev),
      }}
    >
      <div className="flex h-dvh bg-canvas overflow-hidden">
        <Sidebar />

        {/* Main workspace — full width on mobile/tablet, offset by sidebar on desktop */}
        <main className="flex-1 w-full min-w-0 ml-0 lg:ml-sidebar flex flex-col overflow-hidden">
          {children}
        </main>

        {/* Mobile Bottom Quick-Navigation Bar */}
        <nav
          aria-label="Mobile quick navigation"
          className="fixed bottom-0 inset-x-0 h-16 bg-card border-t border-border z-30 flex items-center justify-around px-1 lg:hidden shadow-card"
        >
          {bottomNavItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={!isAdmin}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center flex-1 h-full py-1 text-[9px] min-[360px]:text-[10px] font-semibold transition-colors ${
                  isActive ? 'text-brand' : 'text-muted hover:text-ink'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <span
                    className={`p-1 rounded-md ${
                      isActive ? 'bg-brand-tint text-brand' : 'text-muted'
                    }`}
                  >
                    {item.icon}
                  </span>
                  <span className="mt-0.5 text-center leading-tight">{item.label}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>
      </div>
    </MobileMenuContext.Provider>
  )
}
