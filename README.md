# 🥚 Egg Book — Farm Management System

**Egg Book** is a digital operational ledger, inventory, and financial tracking system purpose-built for poultry and egg farms. It replaces physical paper books with a fast, mobile-friendly interface for farm workers (**Worker Station**) and a comprehensive accounting, reconciliation, and analytics dashboard for farm owners (**Admin Suite**).

---

## ✨ Key Features

### 1. Daily work (staff menu, and the admin's top bar)
- **Record Sale**: by crates or single eggs, paid with Physical or E-cash, or not paid yet (goes under Debtors).
- **Add Eggs** and **Cracked Eggs**.
- **Add Expense**: any category, with a short undo window for staff.
- **Give Feed**: in bags (50 kg) and kilograms.
- These pages show only the form. Staff see their totals and records on **Home**: their sales, eggs, expenses and the feed left. They never see what feed cost, and the date on every form is greyed out for them: only the admin can change it.

### 2. Admin pages
- **Today**: eggs, Physical, E-cash and feed now; today's activity; a reminder from 8 PM until the day is reconciled. Staff see everything they entered that day.
- **Reconciliation**: count eggs, Physical and E-cash, see what is short or over, and lock the day. Its records are then marked Reconciled.
- **Egg Stock**, **Feed**, and **Expenses** (own categories, date and category filters, totals, CSV).
- **Cash Book**: every movement of Physical and E-cash with a running balance, transfers, owner money in and out.
- **Debtors** and **Creditors**: pay in full or in bits; money counts on the day it is paid.
- **Records**: the daily record (opening, gotten, cracked, sold, closing, revenue, expenses, net cash) with a chart and CSV, and every entry in one list.
- **Settings**: users, balances and corrections, expense categories, password.
- **Permanent Ledger Protection (Soft-Delete Only)**:
  - Deleting or deactivating a staff account immediately revokes their system access while **permanently preserving 100% of their historical sales, egg counts, expenses, and audit logs**. All deletions across the backend (`users`, `egg_events`, `expenses`) are strictly soft deletes.
- **Mobile-First & Responsive**:
  - Designed for phones, tablets, and desktops with a slide-out mobile drawer and a sticky bottom quick-navigation bar.

---

## 🛠 Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Backend** | Python 3.11+, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, PyJWT, Bcrypt |
| **Database** | PostgreSQL (production / Neon / Supabase) or SQLite (local/testing) |
| **Frontend** | React 19, TypeScript, Vite, Tailwind CSS, React Router v7, TanStack Query |

---

## 🚀 Getting Started

### Run everything with Docker (easiest)
Needs Docker Desktop and `backend/.env` (copy it from `backend/.env.example` the first time).

```bash
docker compose up -d --build
```

Open **`http://localhost:8080`**. Use the same command again after changing the code. To stop it:

```bash
docker compose down
```

Your records stay in the `postgres_data` volume. **Never add `-v` to `down`: that deletes them.**
The app opens only on this computer, and the database is on port `5435`.

The `eggbook_healthcheck` container checks the backend and its database every 4 minutes. To see the results:

```bash
docker logs --tail 20 eggbook_healthcheck
```

To save a backup:

```bash
docker exec eggbook_db pg_dump -U user --clean --if-exists eggbook > backups/eggbook.sql
```

---

### Prerequisites (running without Docker)
- **Python** `3.11+`
- **Node.js** `18+` and **npm**
- **PostgreSQL** database (or SQLite for local testing)

---

### 1. Backend Setup & Running

1. **Navigate to the backend directory:**
   ```bash
   cd backend
   ```

2. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install Python dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in your `DATABASE_URL` and `SECRET_KEY`:
   ```bash
   cp .env.example .env
   ```
   Example `.env` values:
   ```env
   DATABASE_URL=postgresql://user:password@localhost:5435/eggbook
   SECRET_KEY=replace-with-a-secure-random-secret-key
   ACCESS_TOKEN_MINUTES=30
   TIMEZONE=Africa/Accra
   CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

   SEED_ADMIN_USERNAME=choose-a-username
   SEED_ADMIN_PASSWORD=choose-a-strong-password
   ```

5. **Run database migrations:**
   ```bash
   .venv/bin/alembic upgrade head
   ```

6. **Seed the initial Admin (and optional Staff) account:**
   ```bash
   .venv/bin/python -m scripts.seed_admin
   ```

7. **Start the FastAPI backend server:**
   ```bash
   .venv/bin/uvicorn app.main:app --reload --port 8000
   ```
   - **API Base URL**: `http://localhost:8000`
   - **Interactive Swagger Docs**: `http://localhost:8000/docs`
   - **Health Check Endpoint**: `http://localhost:8000/health` (also available at `/api/health` and `/healthz`)

---

### 2. Frontend Setup & Running

1. **Open a new terminal and navigate to the frontend directory:**
   ```bash
   cd frontend
   ```

2. **Install Node packages:**
   ```bash
   npm install
   ```

3. **(Optional) Configure API URL:**
   By default, the frontend connects to `http://localhost:8000`. To point to a custom backend URL, create `frontend/.env`:
   ```env
   VITE_API_URL=http://localhost:8000
   ```

4. **Start the Vite development server:**
   ```bash
   npm run dev
   ```
   - Open **`http://localhost:5173`** in your browser.

5. **Build for production:**
   ```bash
   npm run build
   ```

---

## 🩺 Health Check

You can verify that the API and database connection are healthy at any time without authentication:

```bash
curl http://localhost:8000/health
```

Example response (`200 OK`):
```json
{
  "status": "ok",
  "app": "Egg Book API",
  "version": "1.0.0",
  "database": "connected",
  "timezone": "Africa/Accra",
  "timestamp": "2026-11-04T08:45:00.000000+00:00"
}
```

---

## 🧪 Running Tests

- **Backend Test Suite (Pytest):**
  ```bash
  cd backend && .venv/bin/pytest
  ```

- **Frontend System Tests:**
  ```bash
  cd frontend && npm test
  ```

---

## 📂 Project Structure

```text
.
├── backend/
│   ├── alembic/              # Database migrations
│   ├── app/
│   │   ├── routers/          # FastAPI route handlers (auth, events, expenses, summary, closings, users, settings, reports)
│   │   ├── services/         # Daily & period book calculations and audit logging
│   │   ├── config.py         # Environment & RBAC permission configuration
│   │   ├── database.py       # SQLAlchemy engine & session management
│   │   ├── main.py           # FastAPI app entrypoint & health check
│   │   ├── models.py         # SQLAlchemy ORM models
│   │   ├── permissions.py    # Role-based permission constants
│   │   ├── schemas.py        # Pydantic v2 request/response schemas
│   │   └── security.py       # JWT authentication & password hashing
│   ├── scripts/              # Admin & staff seeding script (seed_admin.py)
│   └── tests/                # Pytest integration & unit tests
├── frontend/
│   ├── public/               # App logo / favicon.svg
│   ├── src/
│   │   ├── api/              # Typed Axios API client modules
│   │   ├── auth/             # AuthContext, RequireAuth, and permission hooks
│   │   ├── components/       # Layout (AppShell, Sidebar, TopBar) & shared UI components
│   │   ├── lib/              # Egg/crate math, currency formatting, offline outbox queue
│   │   └── pages/            # One file per page
│   └── tests/                # Frontend system verification tests
└── README.md
```

