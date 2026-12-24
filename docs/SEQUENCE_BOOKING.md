# Appointment booking sequence

```mermaid
sequenceDiagram
  actor Patient
  participant Browser
  participant API as Python API
  participant Auth as Session / RBAC
  participant DB as SQLite
  participant Queue as Queue service
  participant Notify as Notification service
  Patient->>Browser: Select doctor, date and slot
  Browser->>API: POST /api/appointments + CSRF
  API->>Auth: Validate session, role and CSRF
  Auth-->>API: Patient authorized
  API->>DB: BEGIN transaction
  API->>DB: Verify slot exists, active and not in past
  API->>DB: Insert confirmed appointment
  DB-->>API: Appointment ID (unique slot constraint)
  API->>Queue: Assign next queue position
  Queue->>DB: Persist queue position
  API->>Notify: Create booking notification
  Notify->>DB: Insert notification
  API->>DB: COMMIT
  API-->>Browser: 201 Created + queue position
  Browser-->>Patient: Show booking confirmation
  Note over DB: Unique partial index prevents two confirmed bookings per slot
```
