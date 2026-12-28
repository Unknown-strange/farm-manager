# Frontend Flow (React)

## 1. Stack
- React 18 + Vite + TypeScript
- React Router v6
- TanStack Query (server state)
- Axios (API client)
- React Hook Form + Zod (forms and validation)
- Tailwind CSS (or your preferred styling)
- Desktop layout first. Mobile responsiveness is added afterwards.

## 2. Project structure
```
frontend/src/
├── api/
│   ├── client.ts            # axios instance + interceptors
│   ├── auth.ts  events.ts  expenses.ts  summary.ts  users.ts  closings.ts  settings.ts
├── auth/
│   ├── AuthContext.tsx      # user, permissions, login(), logout()
│   ├── ProtectedRoute.tsx   # needs login
│   ├── RequirePermission.tsx# needs a permission
│   └── useCan.ts            # can("expenses:read")
├── lib/
│   ├── eggs.ts              # toEggs(), fromEggs(), formatEggs()
│   ├── money.ts             # formatMoney() -> GH₵ 1,250.00
│   └── dates.ts             # today in Africa/Accra, date helpers
├── components/
│   ├── layout/ Sidebar.tsx TopBar.tsx AppShell.tsx
│   ├── EggQuantityInput.tsx
│   ├── CurrencyInput.tsx
│   ├── DataTable.tsx
│   ├── TypeTag.tsx
│   ├── StatCard.tsx  BookRow.tsx
│   ├── ConfirmDialog.tsx  Modal.tsx  Toast.tsx
│   └── DatePicker.tsx
├── pages/
│   ├── Login.tsx
│   ├── Home.tsx                 # staff home (action cards)
│   ├── RecordSale.tsx  EggsReceived.tsx  CrackedEggs.tsx  AddExpense.tsx
│   ├── MyEntries.tsx
│   ├── Dashboard.tsx            # admin daily book
│   ├── Entries.tsx  Expenses.tsx  History.tsx
│   ├── EndOfDay.tsx  Users.tsx  Settings.tsx
│   └── NotFound.tsx  Forbidden.tsx
├── App.tsx  main.tsx
└── .env   # VITE_API_URL=http://localhost:8000
```

## 3. Permission-driven UI
The backend is the real gatekeeper. The frontend only mirrors it so people don't see buttons that will fail.

- After login, `GET /auth/me` returns `{ role, permissions: [...] }`.
- `AuthContext` stores `user` and `permissions`.
- `useCan("expenses:read")` returns true when the list contains the permission or `*`.
- Sidebar items, buttons and routes check permissions, not role names.
  That way a permission change in the backend `.env` flows to the UI with no frontend code change.

```tsx
<RequirePermission permission="expenses:read"><Expenses /></RequirePermission>
{can("events:void_own") && <Button>Void</Button>}
```

## 4. Auth flow
1. App loads -> `AuthContext` looks for a stored token.
2. No token -> redirect to `/login`.
3. Login form submits to `POST /auth/login` -> store token -> `GET /auth/me`.
4. After login, everybody goes to `/today`.
5. Axios request interceptor adds `Authorization: Bearer <token>`.
6. Axios response interceptor: on 401, clear auth and go to `/login`. On 403, show a "Not allowed" toast.
7. Logout clears the token and the TanStack Query cache.

Token storage: keep it in memory plus sessionStorage for refresh survival, or use an httpOnly cookie if the backend adds refresh tokens.

## 5. Routes
| Path | Screen | Needs permission |
|---|---|---|
| /login | Login | public |
| /today | Today (admin) / Home (staff: own totals and records) | any logged in (each part checks its own) |
| /sale | Record Sale | events:create |
| /egg-stock | Egg Stock | summary:read_all |
| /egg-stock/add, /egg-stock/cracked | Add Eggs, Cracked Eggs | events:create |
| /feed | Feed | feed:give or expenses:read |
| /feed/give | Give Feed | feed:give |
| /expenses | Expenses | expenses:read |
| /expenses/add | Add Expense (`?category=feed` to buy feed) | expenses:create |
| /cash-book | Cash Book | closings:manage |
| /debtors, /debtors/creditors | Debtors, Creditors | closings:manage |
| /records | Daily record, chart, CSV | reports:read |
| /records/entries | Every entry, with totals | events:read_all |
| /settings/:tab | Settings | password for all; other tabs by permission |

Old addresses redirect (`REDIRECTS` in `components/layout/navItems.tsx`).
Unknown route -> NotFound. Missing permission -> Forbidden page.

## 6. Layout (desktop)
- Fixed left sidebar (240px): logo, nav items filtered by `can(...)`, Log out at bottom.
- Top bar: page title, date picker where relevant, user name with dropdown.
- Content: max width 1100px, centered, 32px padding.
- Forms: centered card, max width 560px.

Menus live in `components/layout/navItems.tsx`: `WORKER_NAV_ITEMS` (staff menu, and the admin's top bar)
and `ADMIN_NAV_ITEMS` (admin's side menu).

## 7. Core helpers

### eggs.ts
```ts
export const toEggs = (crates: number, eggs: number, perCrate: number) => crates * perCrate + eggs;
export const fromEggs = (total: number, perCrate: number) =>
  ({ crates: Math.floor(total / perCrate), eggs: total % perCrate });
export const formatEggs = (total: number, perCrate: number) => {
  const { crates, eggs } = fromEggs(total, perCrate);
  return `${crates} crate${crates === 1 ? "" : "s"} + ${eggs} egg${eggs === 1 ? "" : "s"}`;
};
```
`eggs_per_crate` is loaded once from `GET /settings` and kept in context.

### EggQuantityInput
Two number fields (Crates, Eggs) with stepper buttons. Live helper "= 503 eggs total".
If eggs >= perCrate, auto-convert. Value passed up to the form is always the single total integer.

## 8. Screen flows

### Login
Username + password -> Sign in -> error "Wrong username or password" -> redirect by permission.

### Forms
There is one form for each job (`EggForm`, `ExpenseForm`, `GiveFeedForm`, `RecordSale`). Buying feed is an expense
in the Feed category with kilograms. Dates can be chosen by people allowed to edit all records.

### Lists
When a table has no room for its columns, `.stack-table` in `index.css` turns each row into a card. Form pages never show lists.
Lists show every date until a filter is chosen (`DateFilter`). `QueryState` shows "Loading" or
"Could not load, try again", so "None" always means none.

### Reconciliation (`/reconciliation`)
`GET /closings/{date}` gives what the book expects. Counting eggs, Physical and E-cash shows over or short,
and any money difference is written in the Cash Book. Opening the day again takes it back.
`GET /closings` lists reconciled days, which `RecordDate` marks on every record, and the days the home page reminds about.

## 9. Data fetching conventions
- One API file per resource.
- `useSave` (lib/hooks.ts) shows the result and refreshes every query, because one entry can change several balances.
- Never call admin-only endpoints from staff screens. Gate the hook with `enabled: can(...)`.

## 10. Forms and feedback
- Every submit button shows a spinner and is disabled while pending.
- Inline field errors from Zod, plus server error messages shown in a toast.
- Enter submits, autofocus first field, logical tab order.
- Destructive actions (void, deactivate, close day) always use ConfirmDialog.
- Empty states have an icon, one line and a button.

## 11. Dev flow
```bash
cd frontend
npm install
cp .env.example .env     # VITE_API_URL=http://localhost:8000
npm run dev              # http://localhost:5173
```
Before merging: `npm run lint && npm run build && npm test`.

## 12. Deployment
`npm run build`, serve `dist/` from Netlify, Vercel or Nginx. Set `VITE_API_URL` to the production API and add that origin to the backend `CORS_ORIGINS`.