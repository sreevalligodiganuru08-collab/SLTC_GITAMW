# SLTC — Student-Led Tech Community

A single-page React + Vite website concept for the Student-Led Tech Community. Built with a navy, white and gold identity based on the supplied official SLTC logo assets.

## What's included

- One-page layout: Hero, About, Main Activities, Vision & Mission, Team, Footer
- Only one top-level action: **Login** (opens the member portal)
- Animated logo reveal and lightweight React Three Fiber scenes across the page
- Scroll-triggered reveals and micro-interactions using Framer Motion
- Responsive layouts and reduced-motion support
- Official SLTC logo assets copied into `public/assets`
- Team cards are editable placeholders; replace initials with approved team photos later
- Django REST Framework backend with session authentication and role-protected APIs
- Separate Student and Lead dashboards connected to persistent portal data

## Run the frontend

1. Install Node.js (18+ recommended).
2. In this folder, run:

```bash
npm install
npm run dev
```

Vite proxies `/api` and `/admin` to the backend at `127.0.0.1:8000`.

To create a production build:

```bash
npm run build
npm run preview
```

## Run the backend

The backend is in `backend/`. Python 3.10+ is required (Python 3.12 recommended). The included settings use a persistent SQLite database for local development and can use MySQL by setting `DB_ENGINE=mysql`.

On Windows PowerShell, from the website project folder:

```powershell
python -m pip install -r backend\requirements.txt
Copy-Item backend\.env.example backend\.env
python backend\manage.py migrate
python backend\manage.py runserver 127.0.0.1:8000
```

In another terminal, run the frontend commands above. SQLite data is stored in `backend\db.sqlite3`. No demo accounts or sample event records are created.

### MySQL configuration

The MySQL 8.0.16+ server must be running, and the configured database must already exist. This minimum ensures MySQL enforces the model `CHECK` constraints. In `backend\.env`, set `DB_ENGINE=mysql`, `DB_NAME`, `DB_USER`, and `DB_PASSWORD` for a least-privilege application account. Set `DJANGO_SECRET_KEY` to a newly generated random value and `DJANGO_DEBUG=false` in production. Configure `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` for the deployed domains, then run migrations against that database. For Vite development ports other than 5173 or 5181, add the exact frontend origin (including scheme and port) to `DJANGO_CSRF_TRUSTED_ORIGINS`. Never commit `backend\.env`.

### Razorpay Test Mode

Paid hackathon registrations use one server-created Razorpay Order per team. The per-person fee and current roster size are snapshotted when the team leader proceeds to checkout; changing a hackathon's fee later does not reprice an existing order. Teams awaiting payment continue to reserve a team slot. A browser close, checkout timeout, or network timeout does not release that slot. The backend verifies Checkout signatures, reconciles saved orders through Razorpay, and accepts signed webhooks idempotently before confirming registration. A retry uses the saved order instead of creating another order.

1. Create or use a Razorpay account and obtain **Test Mode** Key ID and Key Secret from its dashboard. Keep both only in `backend\.env`; never place the secret in React, screenshots, source control, or chat.
2. Set `RAZORPAY_MODE=test`, `RAZORPAY_KEY_ID=rzp_test_...`, and `RAZORPAY_KEY_SECRET=...` in `backend\.env`. The backend rejects a test/live key prefix mismatch.
3. After deployment, configure a Razorpay Test Mode webhook to the HTTPS URL ending in `/api/payments/razorpay/webhook/`. Add the same webhook signing secret to `RAZORPAY_WEBHOOK_SECRET`. Enable `payment.captured`, `payment.failed`, `order.paid`, `refund.created`, `refund.processed`, and `refund.failed` events. Local testing does not expose this machine or use a tunnel; actual webhook delivery is deferred until the public HTTPS backend exists.
4. In the Lead portal, enable **Registration Fee & Payment Settings** and enter the per-person INR fee. The team leader creates the team and invites members; after the roster is complete, the leader reviews the backend-calculated amount and starts UPI Checkout. The registration becomes confirmed only after server-side capture verification.
5. Use Razorpay's Test Mode UPI instruments and confirm the order/payment in the Razorpay dashboard. Verify that the webhook request reaches the endpoint and that student and Lead dashboards show the same verified state. Do not switch to live keys until Test Mode and staging webhook checks pass.

The flow follows Razorpay's [Standard Checkout integration](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/), [payment signature verification](https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/#step-5-verify-payment-signature), and [webhook signature guidance](https://razorpay.com/docs/webhooks/validate-test/). New UPI integrations should use supported UPI Intent/QR options; Razorpay has deprecated UPI Collect for new integrations. See [UPI payment methods](https://razorpay.com/docs/payments/payment-methods/upi/).

See [Deployment readiness](DEPLOYMENT_READINESS.md) for production environment variables, static/media handling, MySQL migration sequence, backups, webhook setup, and the Live Mode gate.

### Payment tests

Run the backend suite without gateway credentials; all Razorpay API responses are mocked:

```powershell
cd backend
python manage.py test sltc_portal
```

The default SQLite run covers calculations, signatures, retries, webhooks, refunds, and team-limit behavior. The concurrent last-slot test is intentionally skipped unless `DB_ENGINE=mysql` points to an **isolated test database** with permission to create/drop Django's temporary test database. When configured, run the same test command; it includes a two-connection InnoDB contention test. Do not point a test run at a production database.

### First Lead account

Create the initial administrator with `python backend\manage.py createsuperuser`, start the backend, then open `http://127.0.0.1:8000/admin/`. Edit that account, set its SLTC portal role to **Lead**, and set its full name. Use this administrator to create the first authorized Lead account. The same account can then be restricted or replaced through the admin site.

Public Lead registration is disabled by default. To enable invitation-only Lead registration, set a private `SLTC_LEAD_INVITE_CODE` in the backend environment file and distribute it only to authorized Leads. The value is validated on the server and is not included in the frontend bundle. Students can register without an invitation.

## Authentication and API

Authentication uses Django's database-backed session cookies, CSRF protection, and Django's password hashing. The frontend does not use localStorage as authorization. API permissions re-check the signed-in user's database role on protected operations.

Main endpoints:

- `GET /api/auth/csrf/`, `POST /api/auth/register/`, `POST /api/auth/login/`, `POST /api/auth/logout/`, `GET /api/auth/me/`
- `GET/PATCH /api/profile/`
- `GET/POST /api/courses/`, `GET/PATCH/DELETE /api/courses/{id}/`, `POST /api/courses/{id}/enroll/`, `GET /api/enrollments/`, `PATCH /api/enrollments/{id}/` (Lead only) — see **Courses module** below
- `GET/POST /api/bootcamps/`, `POST /api/bootcamps/{id}/register/`, `GET /api/bootcamp-registrations/`
- `GET/POST /api/hackathons/`, `POST /api/hackathons/{id}/register/`, `POST /api/hackathons/{id}/submissions/`, `GET /api/hackathon-registrations/`, `GET /api/hackathon-submissions/`, `PATCH /api/hackathon-submissions/{id}/review/`
- `GET/POST /api/mentoring-sessions/`, `POST /api/mentoring-sessions/{id}/register/`, `GET /api/mentoring-registrations/`
- `GET/POST /api/announcements/`, `GET /api/students/`, `GET /api/students/{id}/`, `GET /api/activity/`, `GET /api/analytics/`

### Courses module

Courses follow the SLTC Courses Module architecture: **Student (eligible branch & year) → Access control → Student features**, and **Lead (course instructor) → Lead features**.

- **Access control.** A student confirms their branch (`CSE`, `CSE (AI&ML)`, `ECE`, `EEE`) and year once (`GET/POST /api/courses/access/`). After that only a Lead can correct it (`GET /api/course-learners/?search=`, `PATCH /api/course-learners/{id}/access/`) or Django admin. A course lists `eligible_branches` and `eligible_years` (empty = all). Students see only published courses that match their branch **and** year; every course sub-resource re-checks this on the server.
- **Student features:** course details and curriculum, published class timetable, classroom chat (doubts, replies, reactions), timed online tests (topic / weekly / class, autosaved, auto-submitted, answers revealed after the window closes), weekly tasks (screenshots, videos and links), progress, a feedback form, and the course completion certificate.
- **Lead features:** create & assign courses, set eligibility, upload curriculum modules and materials, publish the timetable, manage the group chat (pin, resolve, delete, pause), create tests and see results, create & evaluate tasks, track learner progress (CSV export, mark complete), read feedback, and generate certificates (issued through the existing certificate system, so they also appear in **My Certificates**).
- **Completion is Lead-controlled.** Students no longer mark a course complete themselves; Leads mark it from Progress or by issuing a certificate.
- **Auto-fill from a curriculum PDF.** In **Create course** (or **Edit Course**), a Lead can upload the course's curriculum PDF. The server reads its text with PyMuPDF and fills the course name, short description and description (overview facts and learning outcomes), suggests the end date from the PDF's duration, and finds each week/module with its topics and its weekly task. The Lead reviews the preview and chooses what to add: the modules, the tasks (saved as **drafts**, due at the end of each week counted from the course start date, so they can be checked before publishing) and the PDF itself as a course material. Existing courses can do the same from **Curriculum → Import from PDF**. Works with text-based PDFs (Word, Google Docs, Canva exports) up to 15 MB and 60 pages; scanned PDFs are reported so details can be typed instead. Nothing is saved until the Lead confirms. Endpoints: `POST /api/courses/curriculum/extract/` (read only) and `POST /api/courses/{id}/curriculum/import/`.
- **Uploads** are stored privately under `backend/private_media/courses/` and served only through permission-checked endpoints, with an extension allow-list and file-signature checks: banners 5 MB (PNG/JPG/WebP), materials 25 MB (PDF, Office, ZIP, CSV, text, notebooks, images), task screenshots 10 MB, task videos 50 MB (MP4/MOV/WebM).
- **API** (all under `/api/`): `courses/{id}/banner/`, `courses/{id}/modules/` (+ `modules/reorder/`), `course-modules/{id}/` (+ `completion/`), `courses/{id}/materials/`, `course-materials/{id}/` (+ `download/`), `courses/{id}/timetable/`, `course-timetable/{id}/`, `courses/{id}/chat/`, `course-chat/{id}/` (+ `reactions/`), `courses/{id}/tests/`, `course-tests/{id}/` (+ `start/`, `attempt/`, `submit/`, `results/`), `courses/{id}/tasks/`, `course-tasks/{id}/` (+ `submission/`, `submissions/`), `course-task-submissions/{id}/review/`, `course-task-files/{id}/download/`, `courses/{id}/progress/`, `courses/{id}/learners/{user_id}/status/`, `courses/{id}/feedback/`, `courses/{id}/certificates/`, `course-certificates/{id}/` (+ `download/`).
- Code lives in `backend/sltc_portal/course_*.py`, `academics.py`, `curriculum_import.py`, migration `0020_courses_module.py`, and `src/components/courses/` with styles in `src/courses.css`. Tests: `python backend\manage.py test sltc_portal.test_courses sltc_portal.test_curriculum_import`.

Hackathon rounds can each have their own submission deadline. Leads review submissions separately and must publish results before students can see evaluation statuses or feedback.

Run backend checks from the project root:

```powershell
python backend\manage.py check
python backend\manage.py test sltc_portal
```

## Important notes

- Start the backend before signing in. The portal uses real accounts and database records; empty states are shown when no content has been entered.
- The 3D scenes are generated with Three.js through React Three Fiber. The About scene combines an opening book, traced circuits, and a growing innovation tree. The supplied official logo artwork itself is kept unchanged and animated as it appears.
- Team member names and roles are kept in `src/data/siteContent.js`; replace initials with approved image URLs when final team portraits are ready.
- Main activity and vision/mission content is kept in `src/data/siteContent.js`.

## Main files

- `src/App.jsx` — page layout, interactions, and login modal
- `src/components/scenes/` — lazy-loaded 3D section scenes
- `src/data/siteContent.js` — editable activities, vision/mission, and team content
- `src/components/Reveal.jsx` — scroll reveal wrapper
- `src/styles.css` — theme, responsive layout and motion
- `src/components/courses/` and `src/courses.css` — portal Courses module (student and Lead workspaces)
- `public/assets/` — official SLTC logo assets
