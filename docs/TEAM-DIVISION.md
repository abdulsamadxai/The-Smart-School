# The Smart School — Terminal Project Team Division (3 Members)

Web Technologies terminal project. The project is divided into three
vertical slices: every member owns complete features end to end
(frontend page + backend API + the database tables behind them), so each
member can demo and defend their part alone in the viva.

Write your names here:

- **Member 1:** ____________________
- **Member 2:** ____________________
- **Member 3:** ____________________

## Sign-in users (final)

Only two users can sign in:

| User | Username | Can do |
| --- | --- | --- |
| Admin | `admin` | Everything: admissions, students, challans, criteria, certificates, and marking fees paid by **Cash or Bank** |
| Director | `director` | Read-only access to all pages and data, plus Director Dashboard: daily Cash/Bank collection totals, slips and reports. Director cannot create, edit, delete, mark paid, issue, promote, save, or record slip prints |

The old **Cash Admin** and **Bank Admin** sign-in users are removed.
Cash and Bank still exist as *payment methods* on fee records, challans
and director reports — the Admin now marks both.

## The division at a glance

| | Member 1 | Member 2 | Member 3 |
| --- | --- | --- | --- |
| **Area** | Admissions & Student Management | Challans, Criteria & Certificates | Authentication, Fees & Director Dashboard |
| **Screens** | Dashboard, Student Detail, Student Records + 5 admission modals | Admission Challan, Monthly Challans, Criteria Settings, Certificates | Login, Fee Records, Director Dashboard |
| **Backend** | Students API, GR number, database setup, seed data | Certificates API, Criteria API, data models | Auth, Fees API, Director API, dashboard stats API |
| **Owned code** | ~2,630 lines | ~2,540 lines | ~2,470 lines |
| **Share** | ~34% | ~33% | ~32% |

Shared foundation (all three members should be able to explain the
basics): `frontend/src/App.jsx` (routing), `frontend/src/api/client.js`
(Axios client + stored credentials), `frontend/src/styles/theme.css`,
`frontend/src/utils/helpers.js`, and the overall stack — React 19 + Vite
frontend, FastAPI REST backend, SQLModel ORM, Supabase PostgreSQL
only (locally and in production), deployed on Vercel (frontend) and
Render (backend).

---

## Member 1 — Admissions & Student Management

**Demo flow:** Dashboard overview → register a new student → schedule
the admission test → enter the score → admission decision → confirm
joining → open the student detail → show Student Records (search,
promote all, export CSV).

**Frontend files**

- `frontend/src/pages/Dashboard.jsx` — admission pipeline overview
- `frontend/src/pages/StudentDetail.jsx`
- `frontend/src/pages/StudentRecordsPage.jsx`
- `frontend/src/components/RegisterModal.jsx`
- `frontend/src/components/ScheduleTestModal.jsx`
- `frontend/src/components/ScoreEntryModal.jsx`
- `frontend/src/components/DecisionModal.jsx`
- `frontend/src/components/JoiningModal.jsx`
- `frontend/src/components/Layout.jsx` — sidebar/navigation shell

**Backend files**

- `backend/routers/students.py` — `GET/POST /students`,
  `GET /students/{id}`, `PATCH .../schedule-test`, `.../enter-score`,
  `.../decide`, `.../confirm-joining`, `.../save-challan`,
  `GET /students/export/csv`, `DELETE /students/{id}`,
  `POST /students/promote-all`
- `backend/gr_number.py` — GR number generation
- `backend/database.py` — engine/session setup, schema creation
- `backend/seed.py` — demo/seed data
- `backend/main.py` — FastAPI app, CORS, router registration

**Must be able to explain:** the admission status flow
(registered → test scheduled → scored → decided → joined), how a PATCH
endpoint updates one step of the pipeline, GR numbers, and how the
database connection uses the required Supabase PostgreSQL
`DATABASE_URL`, with no local database fallback.

## Member 2 — Challans, Criteria & Certificates

**Demo flow:** set an admission criteria rule → generate an admission
fee challan for a student → print it (Bank/School/Student copies) →
monthly challans for a class → certificate issuance with fee clearance
check.

**Frontend files**

- `frontend/src/pages/ChallansPage.jsx` — admission fee challan
- `frontend/src/pages/MonthlyChallansPage.jsx` — monthly batch challans
- `frontend/src/pages/CriteriaSettings.jsx` — admission criteria rules
- `frontend/src/pages/CertificatesPage.jsx` — leaving/character
  certificates with dues clearance
- `frontend/src/components/MonthlyChallanPrint.jsx` — printable challan
- `frontend/src/components/ReceiptPrint.jsx` — printable receipt

**Backend files**

- `backend/routers/certificates.py` — `GET /certificates/stats`,
  `GET /certificates/search`,
  `GET /certificates/student/{id}/clearance`,
  `POST /certificates/student/{id}/pay-admission`,
  `POST /certificates/student/{id}/issue`
- `backend/routers/criteria.py` — `GET/POST /criteria`,
  `PUT/DELETE /criteria/{id}`
- `backend/models.py` — all SQLModel tables (Student, FeeRecord,
  DailySlip, CriteriaSetting, HistoryLog) and their relationships

**Must be able to explain:** how a challan amount is calculated
(fee breakdown, scholarship %), why a certificate cannot be issued
until dues are cleared, the criteria rules, and the database schema —
every table, its key fields, and how students connect to fee records,
and where certificate issuance is recorded on the student.

## Member 3 — Authentication, Fees & Director Dashboard

**Demo flow:** sign in as Admin (show only Admin and Director exist) →
Fee Records: mark a fee paid by Cash and one by Bank, filter and print
the daily report → sign out, sign in as Director → Director Dashboard
daily Cash/Bank totals and slip status, and show Director cannot change anything.

**Frontend files**

- `frontend/src/pages/LoginPage.jsx` — role selector (Admin / Director)
- `frontend/src/pages/FeeRecordPage.jsx` — fee records, mark paid
  (Cash/Bank), revert, daily report printing
- `frontend/src/pages/DirectorDashboard.jsx` — daily collection audit

**Backend files**

- `backend/auth.py` — HTTP Basic Auth, role check
  (`admin` / `director`), production password guard
- `backend/routers/fees.py` — `GET /fees/me`, `GET /fees/records`,
  `POST /fees/initialize`, `POST /fees/batch-save`,
  `PUT /fees/records/{id}/toggle-status` (with `payment_method`),
  daily-slip endpoints, arrears and fee history
- `backend/routers/director.py` — `GET /director/stats` (director only)
- `backend/routers/dashboard.py` — `GET /dashboard/stats`

**Must be able to explain:** how sign-in works (credentials stored in
the browser, sent as HTTP Basic Auth on every API call, backend returns
the role), why GET endpoints accept both Admin and Director while every POST/PUT/PATCH/DELETE mutation is Admin-only (Director is read-only),
how Cash/Bank payment methods are recorded, and how the daily totals
and slip-print status are calculated.

---

## Suggested presentation order

1. **Member 3 (2 min):** project intro + sign-in as Admin, explain the
   two roles.
2. **Member 1:** admissions pipeline and student management demo.
3. **Member 2:** criteria, challans, printing, certificates demo.
4. **Member 3:** fee records (Cash/Bank marking), then Director sign-in
   and dashboard, closing summary.

Each member presents roughly one third of the time, matching the code
split above.
