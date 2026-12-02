# SLTC Hackathon Portal: deployment readiness

This checklist records what is prepared and what must happen before a public deployment. The project remains in local SQLite and Razorpay Test Mode until the migration, staging, webhook, and recovery checks below pass. Do not switch to Live Mode as part of local testing.

## Local development baseline

- Use Python 3.10 or later; Python 3.12 is recommended. The backend requirement set pins Django 5.2 LTS and current compatible REST, MySQL, PDF, and rendering packages.
- Keep `backend/.env` private. `backend/.env.example` has empty credential slots; fill credentials only in the private file. `.gitignore` excludes `.env`, SQLite, generated static files, and private uploads.
- Local default remains `DB_ENGINE=sqlite`. Do not change this while working against the existing local records.
- Start the backend from `backend/` and the frontend from the project root. The Vite development proxy forwards `/api` and `/admin` to Django.
- Local test orders can be created with Test Mode API credentials. A Razorpay-created order has no payment until Checkout is completed.
- Razorpay cannot deliver webhooks to `127.0.0.1`; do not expose this workstation or use a tunnel for this project. Local webhook behavior is covered by signed, mocked automated tests.

For a clean local Python environment on Windows:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

If the machine lacks disk space, free space before creating the environment. Do not install project dependencies into the system Python.

## Environment variables

Set these in the deployment platform's secret/environment store. Do not put secrets in frontend build variables, source code, logs, screenshots, or `backend/.env.example`.

| Variable | Production requirement |
| --- | --- |
| `DJANGO_DEBUG` | `false` |
| `DJANGO_SECRET_KEY` | New, randomly generated secret; never reuse the development key |
| `DJANGO_ALLOWED_HOSTS` | Exact backend hostnames, comma-separated |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Exact HTTPS browser origins, including scheme and any non-default port |
| `DJANGO_TIME_ZONE` | `Asia/Kolkata` unless the product explicitly adopts another zone |
| `DJANGO_SECURE_SSL_REDIRECT` | `true` |
| `DJANGO_TRUST_X_FORWARDED_PROTO` | `true` only when a trusted reverse proxy removes client-supplied forwarded headers and sets `X-Forwarded-Proto` itself |
| `DJANGO_SECURE_HSTS_SECONDS` | Start at `0`; raise only after HTTPS and redirects are verified (for example, `31536000`) |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | Enable only when every subdomain is HTTPS-only |
| `DJANGO_SECURE_HSTS_PRELOAD` | Enable only after the domain and all subdomains satisfy preload requirements |
| `DB_ENGINE` | `mysql` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Required MySQL database and least-privilege application credentials |
| `DB_HOST`, `DB_PORT` | MySQL endpoint and port; port defaults to `3306` |
| `FRONTEND_BASE_URL` | Public HTTPS frontend URL used to build password reset links |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | Production SMTP server settings for password reset email; keep credentials in the platform's secret store |
| `DEFAULT_FROM_EMAIL` | Verified sender address for account emails |
| `RAZORPAY_MODE` | Keep `test` during local and staging verification |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Test credentials for staging; both remain backend-only |
| `RAZORPAY_WEBHOOK_SECRET` | A separate webhook signing secret, configured after the public HTTPS endpoint exists |
| `SLTC_LEAD_INVITE_CODE` | Optional private invitation value; leave unset if public Lead registration is disabled |

`DJANGO_TRUST_X_FORWARDED_PROTO=true` is safe only behind a proxy that overwrites the header. Never trust arbitrary client-provided `X-Forwarded-Proto` values. HSTS is deliberately opt-in so it is not applied before the HTTPS deployment is stable.

The application does not configure cross-origin credentialed CORS. Prefer a same-origin reverse proxy: serve the React site and proxy `/api/` and `/admin/` to Django. If the frontend and API must use different origins, add an explicit allowlist and credentialed CORS configuration before deployment; do not use wildcard origins with session cookies.

In local `DEBUG` mode, the default email backend writes password reset email content to the Django console. Configure SMTP in the private backend environment for delivery to an inbox. Production must use a working SMTP service and HTTPS `FRONTEND_BASE_URL` before enabling password resets for real users.

## Production build and serving

1. Build the frontend with `npm ci` and `npm run build`; deploy the generated `dist/` directory to a static web server or CDN.
2. Run Django under a production WSGI/ASGI server, not `runserver`, behind an HTTPS reverse proxy. Proxy `/api/` and `/admin/` to Django and forward the original host and trusted HTTPS scheme.
3. Run `python manage.py collectstatic` during release. Serve Django admin assets from `STATIC_ROOT` (`backend/staticfiles/`) through the static server or CDN.
4. Keep `backend/private_media/` on durable private storage. Submission files and uploaded certificate signatures are served through permission-checked API endpoints; do not expose the media directory as a public static path.
5. Configure request size limits consistently with the API's upload limits. Monitor application and proxy errors, database health, payment reconciliation failures, and Razorpay webhook delivery. Never log API secrets, webhook secrets, UPI PINs, OTPs, or banking credentials.
6. Before release, run `python manage.py check --deploy`, `python manage.py check`, `python manage.py makemigrations --check --dry-run`, the full Django test suite, and `npm run build` in the release environment.

## SQLite-to-MySQL migration plan (not run)

The settings currently support SQLite and MySQL. `JSONTextField` is stored as portable text, and the migrations inspected contain no SQLite-only SQL. PyMySQL is wired through the MySQLdb compatibility shim. The models use foreign keys, unique constraints, and `CHECK` constraints; use MySQL 8.0.16 or later with InnoDB so those checks are enforced. Code paths that rely on `select_for_update()` need InnoDB and a concurrency test on the actual target MySQL version.

Migrations create/alter schema; they do **not** copy existing SQLite rows into MySQL. Preserve both the database and uploaded files during migration:

1. Rehearse on a copy of the SQLite database and `backend/private_media/`. Stop writes before taking the final SQLite file copy, and keep the original SQLite file unchanged.
2. Create a new, empty MySQL database with `utf8mb4` and InnoDB. Use a migration account that can create/alter schema; use a separate, less privileged runtime account where practical.
3. Point a separate migration process at the new MySQL database using the variables above. Run `python manage.py check --database default` and `python manage.py migrate` there. Do not point test or migration commands at production data during rehearsal.
4. Export records from the SQLite copy with Django's fixture tools or a reviewed migration script, preserving natural foreign keys and custom user records. Import into MySQL only after schema creation. Copy `private_media` to durable private storage so stored file paths resolve.
5. Compare row counts and key relationships for users, hackathons, registrations, teams, memberships, team payments, refunds, and webhook events. Check representative downloaded private files and payment references. Record any excluded or transformed rows.
6. Run the complete suite against an isolated MySQL test database. In particular, enable the InnoDB last-team-slot contention test; Django's test runner needs permission to create/drop its test database. Also exercise team joining versus payment-order creation and duplicate registration requests under concurrency.
7. Perform a read-only review and restore rehearsal before any production cutover. Keep the SQLite backup and private-media backup until the MySQL deployment has passed its acceptance window.

The current local SQLite test run cannot establish MySQL locking correctness. Do not run the MySQL test suite against a production database.

## Razorpay Test Mode and webhook setup after deployment

Keep `RAZORPAY_MODE=test` through staging. After the backend is deployed at a public HTTPS hostname:

1. Set a dedicated webhook signing secret in the deployment secret store as `RAZORPAY_WEBHOOK_SECRET`; it is distinct from the API Key Secret.
2. In the Razorpay Dashboard's **Test Mode**, create a webhook at `https://<public-backend-host>/api/payments/razorpay/webhook/` and enter the same webhook secret.
3. Enable `payment.captured`, `payment.failed`, `order.paid`, `refund.created`, `refund.processed`, and `refund.failed`.
4. Complete a Test Mode checkout and verify a captured payment confirms the registration. Verify the webhook delivery returns 2xx and the event is recorded once. Resend a delivered event and confirm it is idempotent. Test a failed payment and confirm it does not increase successful collections.
5. Review Razorpay delivery logs and application records together. Do not call the webhook tested until Razorpay has actually delivered events to the deployed endpoint.

The local endpoint keeps signature verification enabled even while `RAZORPAY_WEBHOOK_SECRET` is unset. A webhook request in that state is rejected as unavailable; this is expected until deployment configuration is complete.

## Backups and recovery

- Back up the MySQL database and private media on a schedule, encrypt backups at rest, restrict access, and set a retention policy.
- Take a coordinated database and media backup before schema migrations and payment-related releases. Database backups alone do not preserve uploaded files.
- Test restoring both into an isolated environment and verify login, event, team, registration, payment reference, and private-file access.
- Keep a documented rollback release and database restore point. Do not roll back schema or payment records by deleting successful transactions; reconcile with Razorpay and use the refund flow when a refund is required.

## Live Mode activation gate (not approved or performed)

Do not set `RAZORPAY_MODE=live` or use live keys until all of these are complete:

- Python and frontend dependency checks pass on the deployment image.
- MySQL migration, data comparison, backups, and restore rehearsal pass.
- The deployed HTTPS application passes Django deployment checks and the full manual student-to-payment flow in Test Mode.
- Test Mode checkout success/failure, server-side verification, webhook delivery/idempotency, student status, and Lead collection reporting agree.
- Automatic capture behavior is confirmed, support/monitoring ownership is defined, and the Razorpay account is approved for live transactions.
- A new Live Mode Key ID/Secret pair is stored only in the backend secret store, `RAZORPAY_MODE` is deliberately changed to `live`, and webhook events remain signed with the separate webhook secret.

This project has not been migrated to MySQL, publicly deployed, or tested with a delivered Razorpay webhook as part of this work.
