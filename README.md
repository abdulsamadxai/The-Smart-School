# The Smart School — Admission Control Room

Admission pipeline management for The Smart School, Bara Kahu Campus
(Islamabad): student registration, test scheduling and scoring, decisions,
fees and challans, certificates, and a director dashboard.

Live: frontend on Vercel, API on Render. See `docs/DEPLOY.md` to deploy.

## Layout

- `frontend/` — React 19 + Vite app (plain CSS, react-router-dom, axios).
  Deploy root is `frontend/`; see `frontend/vercel.json`.
- `backend/` — FastAPI app (SQLModel). Run from `backend/`:
  `uvicorn main:app --reload --port 8000`. Deployed by Render from
  `render.yaml` (`rootDir: backend`).
- `database/` — one-off database tools and data. NOT part of the running
  app. `migrations/` holds the optional SQL backfill for an existing
  database; `import-templates/` holds the student import templates;
  `migrate_to_supabase.py` and `reset_seq_final.py` are manual tools.
  Never run `migrate_to_supabase.py` against live data without a backup:
  it deletes rows in the target first.
- `docs/` — deployment guide (`DEPLOY.md`), the 3-member terminal
  project division (`TEAM-DIVISION.md`), and the n8n receipt
  automation workflow export.

## Local development

```bash
# Backend (from backend/): copy .env.example to .env and fill it in
pip install -r requirements.txt
uvicorn main:app --reload --port 8000

# Frontend (from frontend/)
npm ci
npm run dev        # talks to http://localhost:8000 by default
```

## Database

Supabase PostgreSQL only, locally and in production, via the required
`DATABASE_URL` (see `backend/.env.example`). There is no local file
database: the backend refuses to start if `DATABASE_URL` is missing or
is not a PostgreSQL connection string. The app creates the schema on
first boot and backfills missing columns itself (`backend/database.py`).
