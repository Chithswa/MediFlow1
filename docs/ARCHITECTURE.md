# Architecture and flows
```mermaid
flowchart TD
  Browser[HTML CSS Vanilla JS] -->|JSON HTTP| Server[Core Python HTTP Server]
  Server --> Auth[Authentication and Role Checks]
  Server --> Services[Booking Queue Waitlist Logic]
  Services --> DB[(SQLite Database)]
  Server --> Static[Static Frontend Files]
```

## Booking sequence
```mermaid
sequenceDiagram
  actor Patient
  participant UI as Browser UI
  participant API as Python API
  participant DB as SQLite
  Patient->>UI: Select doctor, date and slot
  UI->>API: POST /api/appointments
  API->>DB: Begin transaction and read slot
  DB-->>API: Slot and availability
  API->>DB: Insert confirmed appointment
  DB->>DB: Enforce unique active slot index
  DB-->>API: Appointment ID and queue position
  API->>DB: Insert notification
  API-->>UI: 201 booking confirmed
  UI-->>Patient: Show confirmation and queue position
```

## Use cases
```mermaid
flowchart LR
  Patient((Patient)) --> Register[Register / Login]
  Patient --> Search[Search doctors]
  Patient --> Book[Book / Cancel appointment]
  Patient --> Queue[Track queue]
  Patient --> Wait[Join waitlist]
  Doctor((Doctor)) --> Schedule[Manage schedule]
  Doctor --> Status[Update appointment status]
  Doctor --> ViewQueue[View patient queue]
  Admin((Admin)) --> CRUD[Manage users, doctors, departments]
  Admin --> Appt[Manage appointments and slots]
  Admin --> Reports[View analytics]
```

## Data flow
```mermaid
flowchart TD
  A[User input] --> B[Browser validation]
  B --> C[HTTP JSON request]
  C --> D[Authentication / role check]
  D --> E[Server-side validation]
  E --> F[SQLite transaction]
  F --> G[JSON response]
  G --> H[Update dashboard]
```
