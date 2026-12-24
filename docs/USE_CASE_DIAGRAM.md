# MediFlow use-case diagram

```mermaid
flowchart LR
  Patient([Patient])
  Doctor([Doctor])
  Admin([Hospital administrator])
  subgraph MF[MediFlow]
    A[Register / sign in]
    B[Search doctors and departments]
    C[Book / cancel / reschedule appointment]
    D[Join waitlist and accept slot offer]
    E[Track queue and notifications]
    F[Manage availability]
    G[View daily appointments and update outcomes]
    H[Manage users, doctors and patients]
    I[Manage departments, slots and appointments]
    J[Monitor waitlists and analytics]
    K[Review staff-only no-show estimates]
  end
  Patient --> A
  Patient --> B
  Patient --> C
  Patient --> D
  Patient --> E
  Doctor --> A
  Doctor --> F
  Doctor --> G
  Doctor --> K
  Admin --> A
  Admin --> H
  Admin --> I
  Admin --> J
  Admin --> K
```
