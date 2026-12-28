import type { ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from '@/auth/AuthContext'
import { ProtectedRoute } from '@/auth/ProtectedRoute'
import { RequirePermission } from '@/auth/RequirePermission'
import { ToastProvider } from '@/components/Toast'
import { AppShell } from '@/components/layout/AppShell'
import { REDIRECTS } from '@/components/layout/navItems'
import { CashBook } from '@/pages/CashBook'
import { Debtors } from '@/pages/Debtors'
import { EggStock } from '@/pages/EggStock'
import { Expenses } from '@/pages/Expenses'
import { Feed } from '@/pages/Feed'
import { Forbidden } from '@/pages/Forbidden'
import { Login } from '@/pages/Login'
import { NotFound } from '@/pages/NotFound'
import { Reconciliation } from '@/pages/Reconciliation'
import { Records } from '@/pages/Records'
import { RecordSale } from '@/pages/RecordSale'
import { Settings } from '@/pages/Settings'
import { Today } from '@/pages/Today'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 30_000,
    },
  },
})

const allow = (permission: string, page: ReactNode) => (
  <RequirePermission permission={permission}>{page}</RequirePermission>
)

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <ToastProvider>
            <Routes>
              <Route path="/login" element={<Login />} />
              <Route
                path="/*"
                element={
                  <ProtectedRoute>
                    <AppShell>
                      <Routes>
                        <Route index element={<Navigate to="/today" replace />} />
                        <Route path="today" element={<Today />} />
                        <Route path="sale" element={allow('events:create', <RecordSale />)} />
                        <Route path="egg-stock" element={allow('summary:read_all', <EggStock />)} />
                        <Route path="egg-stock/add" element={allow('events:create', <EggStock form="received" />)} />
                        <Route path="egg-stock/cracked" element={allow('events:create', <EggStock form="cracked" />)} />
                        <Route path="feed" element={allow('feed:give,expenses:read', <Feed />)} />
                        <Route path="feed/give" element={allow('feed:give', <Feed giving />)} />
                        <Route path="expenses" element={allow('expenses:read', <Expenses />)} />
                        <Route path="expenses/add" element={allow('expenses:create', <Expenses adding />)} />
                        <Route path="cash-book" element={allow('closings:manage', <CashBook />)} />
                        <Route path="reconciliation" element={allow('closings:manage', <Reconciliation />)} />
                        <Route path="debtors" element={allow('closings:manage', <Debtors side="debtor" />)} />
                        <Route path="debtors/creditors" element={allow('closings:manage', <Debtors side="creditor" />)} />
                        <Route path="records" element={allow('events:read_all,reports:read', <Records key="daily" />)} />
                        <Route path="records/entries" element={allow('events:read_all', <Records key="entries" entries />)} />
                        <Route path="settings/:tab?" element={<Settings />} />
                        {Object.entries(REDIRECTS).map(([from, to]) => (
                          <Route key={from} path={from} element={<Navigate to={to} replace />} />
                        ))}
                        <Route path="forbidden" element={<Forbidden />} />
                        <Route path="*" element={<NotFound />} />
                      </Routes>
                    </AppShell>
                  </ProtectedRoute>
                }
              />
            </Routes>
          </ToastProvider>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
