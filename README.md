# MediFlow — Intelligent Hospital Appointment & Patient Flow Management

MediFlow is a portfolio-level hospital appointment and patient-flow demonstration built with **Core Python (standard library), SQLite, HTML5, CSS3 and vanilla JavaScript**. It intentionally avoids Flask, Django, React and Angular so the backend can be understood and explained using ordinary Python concepts.

> **Safety and deployment notice:** MediFlow is a synthetic-data educational demonstration, not a certified clinical record system. Do not enter real patient information. The built-in `http.server` is for local development only. A production deployment needs a production-grade server, durable sessions, HTTPS, security review, backups, audit logging, rate limiting, monitoring, and applicable healthcare/privacy compliance.

## 1. Project objectives

- Let patients discover doctors and book, cancel or reschedule appointments.
- Let doctors manage their own availability and appointment outcomes.
- Give administrators CRUD control over hospital users, doctors, departments, appointments, slots and waitlists.
- Maintain a fair appointment queue and estimate waiting time transparently.
- Recover cancelled slots through an expiring, first-eligible waitlist offer.
- Provide hospital analytics and an optional staff-only no-show estimate using synthetic training data.

## 2. Technology stack

| Layer | Technology |
|---|---|
| Backend / HTTP | Python 3 standard library (`http.server`, `sqlite3`, `hashlib`, `threading`) |
| Database | SQLite |
| Frontend | HTML5, CSS3, vanilla JavaScript |
| Charts | Chart.js (CDN) |
| Icons | Font Awesome (CDN) |
| Optional ML | scikit-learn (`requirements-ml.txt`) |
| Tests | Python `unittest` |

The core application has no required third-party Python packages. The optional ML dependency is installed separately.

## 3. Roles and functionality

### Patient
- Register, log in, update profile and view notifications.
- Search doctors by name, specialization and department.
- View availability and book a slot.
- Cancel and reschedule confirmed appointments.
- View appointment history, queue position and estimated wait.
- Join a doctor/date waitlist and accept or decline a released-slot offer.

### Doctor
- Secure role-specific login and dashboard.
- View their own appointments and patient queue.
- Mark appointments completed or no-show.
- Create, edit and remove their own unbooked availability slots.
- Access staff-only no-show estimate results limited to their own patients.

### Administrator
- Dashboard with hospital-wide totals and department distribution.
- CRUD doctors, user accounts/patients, departments and doctor slots.
- Create, update status and cancel appointments.
- Review and remove waitlist entries.
- View analytics and staff-only no-show estimates.
- Deactivation is used for user/doctor accounts to preserve historical appointment relationships.

## 4. Smart features

### Queue management
- Confirmed appointments receive a queue position.
- Completing, cancelling or rescheduling an appointment recalculates the affected day's queue.
- The patient-facing wait estimate is `(queue position - 1) × 15 minutes`.
- The 15-minute service duration is a configurable demonstration assumption, not a clinical prediction.
- The queue view polls the API every 15 seconds while open; this is the local demonstration alternative to WebSockets.

### Cancellation and waitlist recovery
- A cancellation releases its slot.
- The oldest eligible `waiting` entry for that doctor and date is offered the slot.
- The offer expires after 10 minutes.
- A background worker checks expiry every 15 seconds and automatically offers the slot to the next eligible person.
- Accepting an offer inserts a confirmed appointment; a unique partial index prevents double claims.
- If a user accepts after expiry, the API rejects the claim and moves the offer forward.

### Doctor availability
- Doctors and administrators can add availability.
- Doctors can edit or remove their own slots if they have no appointment history.
- Overlapping doctor slots are rejected by server-side validation.
- Slots with appointment history cannot be destructively edited or deleted.

### Multilingual interface
- English, Kannada and Hindi navigation labels are available through the language selector. This is interface-label translation, not full translation of every clinical or administrative text.

### Analytics
- Appointment outcome counts, department distribution and doctor workload.
- Daily appointment totals are exposed by `/api/admin/analytics`.
- Chart.js displays dashboard visualisations.

### Optional no-show ML extension
- Uses synthetic historical appointment outcomes and a Random Forest classifier.
- Reports accuracy, precision, recall and F1 on a held-out split.
- Results are labelled as estimates and only visible to authorized staff.
- Predictions must never be used to deny, delay or restrict appointments.
- The small seeded dataset is only for demonstrating the end-to-end ML flow; its metrics are not statistically meaningful for real-world decisions.

## Progressive Web App (PWA)

MediFlow can be installed from a supported browser on Android, iOS (Add to Home Screen), and desktop. The website and installed PWA use the same backend and database. The PWA includes an app manifest, app icons, standalone display mode, service worker, and offline shell. Private API responses and patient data are intentionally never cached. Offline use is limited to the app shell; booking and queue operations require connectivity. See `PWA_AND_DEPLOYMENT.md` for installation and deployment details.

## 5. Installation and run

### Requirements
- Python 3.10+
- Modern browser
- Internet access for hosted Inter/Font Awesome/Chart.js assets (the core application still runs without them; charts and icons may not load offline).

### Windows
1. Extract the project ZIP.
2. Open the `MediFlow` folder in VS Code.
3. Open Terminal / PowerShell:

```powershell
python app.py
```

4. Visit `http://127.0.0.1:8000`.

### macOS / Linux

```bash
cd MediFlow
python3 app.py
```

Open `http://127.0.0.1:8000`.

The database is created at `database/mediflow.db`; synthetic sample data is inserted only when the database is empty. Schema migrations run at startup, including the active-only booking uniqueness rule. To start fresh, stop the server and delete `database/mediflow.db`; the next run seeds a new demonstration database.

### Optional ML setup

Core MediFlow runs without scikit-learn. To enable the no-show prediction page:

```bash
python -m pip install -r requirements-ml.txt
```

Restart the server and sign in as admin or doctor. If the model cannot train or scikit-learn is absent, the endpoint returns a clear explanation instead of breaking the dashboard.

## 6. Demo credentials

| Role | Email | Password |
|---|---|---|
| Administrator | `admin@mediflow.test` | `Admin@123` |
| Doctor 1 | `doctor1@mediflow.test` | `Doctor@123` |
| Patient 1 | `patient1@mediflow.test` | `Patient@123` |

There are 10 synthetic doctors, 20 synthetic patients, 6 departments, 420 availability slots and demonstration appointments/waitlist/notifications. The same default password is used for seeded doctor and patient accounts. These credentials are for local demonstration only; change or remove them before any deployment.

## 7. Project structure

```text
MediFlow/
├── app.py                     # Python HTTP server, API, services and SQLite access
├── README.md
├── requirements.txt           # No required external Python packages
├── requirements-ml.txt        # Optional scikit-learn dependency
├── .env.example
├── .gitignore
├── run.sh
├── run.bat
├── database/                  # Runtime SQLite database (ignored by Git)
├── frontend/
│   ├── index.html
│   ├── manifest.webmanifest
│   ├── sw.js
│   ├── offline.html
│   ├── icons/
│   ├── css/style.css
│   └── js/app.js
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SYSTEM_ARCHITECTURE.md
│   ├── ER_DIAGRAM.md
│   ├── USE_CASE_DIAGRAM.md
│   ├── DATA_FLOW_DIAGRAM.md
│   ├── SEQUENCE_BOOKING.md
│   └── PORTFOLIO_DEMO.md
└── tests/
    ├── test_core.py
    ├── test_workflows.py
    └── test_api.py
```

## 8. Database design

Tables: `users`, `patients`, `doctors`, `departments`, `doctor_slots`, `appointments`, `waitlist`, `notifications`.

Important integrity controls:
- Foreign keys enabled for every SQLite connection.
- Unique email, doctor-user and patient-user constraints.
- Unique doctor/date/start slot constraint.
- Partial unique index on `(patient_id, slot_id)` prevents duplicate active bookings while allowing a patient to rebook a previously cancelled slot.
- Partial unique index allows at most one `confirmed` appointment per slot while retaining cancelled/completed history.
- Appointment writes are performed inside SQLite transactions.
- Doctor overlap validation checks existing time ranges before inserting/updating a slot.

See `docs/ER_DIAGRAM.md` for the entity relationship diagram and the other `docs/` Mermaid files for use-case, data-flow, architecture and booking-sequence diagrams. `docs/PORTFOLIO_DEMO.md` provides a role-by-role interview demonstration script.

## 9. API reference

All API responses are JSON. Authentication uses an HttpOnly session cookie; state-changing requests (except initial registration/login) require the session CSRF token in `X-CSRF-Token`.

| Method | Endpoint | Access | Purpose |
|---|---|---|---|
| POST | `/api/register` | Public | Patient registration |
| POST | `/api/login` | Public | Login |
| POST | `/api/logout` | Signed in | Logout |
| GET | `/api/me` | Public | Current session and CSRF token |
| GET | `/api/doctors` | Public | Active doctor directory |
| GET | `/api/departments` | Public | Departments |
| GET | `/api/slots?doctor_id=1&date=YYYY-MM-DD` | Public | Doctor slot availability |
| GET/POST | `/api/appointments` | Signed in / patient | List and book |
| PUT/DELETE | `/api/appointments/{id}` | Owner / doctor / admin as applicable | Reschedule, update outcome or cancel |
| GET | `/api/queue` | Signed in | Role-scoped queue and wait estimates |
| GET/POST | `/api/waitlist` | Signed in / patient | View and join waitlist |
| POST | `/api/waitlist/{id}` | Offer owner / admin | Accept or decline offer |
| GET | `/api/notifications` | Signed in | Own notifications |
| PUT | `/api/profile` | Signed in | Update own profile |
| GET | `/api/doctor/slots` | Doctor | Own schedule |
| POST/PUT/DELETE | `/api/doctor/slots[/{id}]` | Doctor | Manage own unbooked slots |
| GET | `/api/admin/summary` | Admin | Hospital summary |
| GET | `/api/admin/analytics` | Admin | Daily trends and doctor workload |
| GET | `/api/admin/users` | Admin | User list including patient relation ID |
| POST/PUT/DELETE | `/api/admin/users[/{id}]` | Admin | User CRUD/deactivation |
| GET | `/api/admin/doctors` | Admin | Doctor records |
| POST/PUT/DELETE | `/api/admin/doctors[/{id}]` | Admin | Doctor CRUD/deactivation |
| GET/POST/PUT/DELETE | `/api/admin/departments[/{id}]` | Admin | Department CRUD |
| POST/PUT/DELETE | `/api/admin/slots[/{id}]` | Admin | Slot management |
| POST/PUT/DELETE | `/api/admin/appointments[/{id}]` | Admin | Appointment management |
| DELETE | `/api/admin/waitlist/{id}` | Admin | Remove waitlist entry |
| GET/POST/DELETE | `/api/admin/notifications[/{id}]` | Admin | List, send targeted/broadcast notification, delete notification |
| GET | `/api/admin/predictions` | Admin / doctor | Staff-only no-show estimate and evaluation |

## 10. Tests

Run all unit, service and HTTP integration tests:

```bash
python -m unittest discover -s tests -v
```

The suite covers password hashing, duplicate active booking prevention, cancelled-slot recovery, queue recalculation, waitlist offer/expiry progression, overlap detection, role permissions, doctor-only schedule access, patient booking/cancellation and admin department creation.

## 11. Security notes

Implemented for the local demonstration:
- PBKDF2-HMAC-SHA256 salted password hashes.
- HttpOnly, SameSite=Lax session cookie; `Secure` cookie flag when `PRODUCTION` is set.
- Session-based role checks on protected APIs.
- CSRF token required on authenticated state-changing requests.
- SQL parameters used for user-controlled database values.
- Password hashes excluded from API responses.
- User/doctor deactivation preserves linked history.
- SQLite foreign keys and transaction boundaries.

Before deployment, additionally implement durable server-side sessions, TLS termination, request rate limiting, password reset and stronger password policy, audit trail, CSP/security headers, log redaction, backups, monitoring, secrets management, database migration plan and an independent security/privacy review. `http.server` is not a production web server.

## 12. Deployment notes

This release is intended for local demos and portfolio review. Do not expose `python app.py` directly to the public internet. For deployment, replace the development HTTP server with a production-grade server and move session state to a durable store. SQLite is suitable for this local single-instance demonstration; PostgreSQL support requires a database adapter/migration layer and deployment-specific testing and is not claimed as implemented in this simple-Python edition.

## 13. Publish to GitHub

Create an empty GitHub repository, then from the project folder run:

```bash
git init
git add .
git commit -m "Build MediFlow hospital appointment platform"
git branch -M main
git remote add origin https://github.com/YOUR-USERNAME/MediFlow.git
git push -u origin main
```

Do not commit `.env`, local database files, real patient data or private deployment credentials. The supplied `.gitignore` excludes the local SQLite database and Python cache files.

## 14. Screenshots

Run the project and add screenshots here:
- Landing page
- Patient dashboard and booking flow
- Doctor queue and schedule management
- Admin CRUD and analytics
- Waitlist offer and ML estimate page

## 15. Future extensions

- Production server adapter and PostgreSQL repository/migrations.
- Persistent distributed sessions and multi-instance queue events.
- Email/SMS notification providers.
- Audit logs, CSV/PDF report exports and accessibility audit.
- Larger, validated, privacy-reviewed ML dataset and model monitoring.

### Troubleshooting: `no such column: active`

This happens when an older `database/mediflow.db` is being reused. The current startup migration adds the missing `users.active` column automatically. Stop the server, replace the old `app.py` with this updated version, and run `python app.py` again. Existing users and appointments are preserved. If you do not need existing data, you can alternatively delete `database/mediflow.db` and restart to recreate and reseed the demo database.
