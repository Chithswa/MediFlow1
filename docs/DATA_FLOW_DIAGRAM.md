# MediFlow data-flow diagram

```mermaid
flowchart TD
  P[Patient browser] -->|HTTPS / JSON| API[Python HTTP API]
  D[Doctor browser] -->|HTTPS / JSON| API
  A[Admin browser] -->|HTTPS / JSON| API
  API --> AUTH[Session and role checks]
  AUTH --> SVC[Appointment / queue / waitlist services]
  SVC <--> DB[(SQLite relational database)]
  SVC --> N[In-app notifications]
  N --> DB
  SVC --> Q[Queue estimator]
  SVC --> ML[Optional staff-only ML estimator]
  API --> UI[HTML / CSS / vanilla JavaScript]
  UI --> CH[Chart.js analytics]
```

## Key flows
- Booking: authenticated patient → CSRF + role validation → slot validation → transactional insert → queue position → notification.
- Cancellation: authorized owner/staff → appointment cancellation → queue recalculation → next eligible waitlist offer → 10-minute expiry worker.
- Analytics: administrator → aggregate SQL queries → dashboard metrics and Chart.js.
- No-show estimate: staff-only endpoint → synthetic historical data → optional scikit-learn model → estimate + evaluation metrics. The estimate never changes booking eligibility.
