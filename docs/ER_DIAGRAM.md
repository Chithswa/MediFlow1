# MediFlow ER Diagram
```mermaid
erDiagram
  USERS ||--o| PATIENTS : has
  USERS ||--o| DOCTORS : has
  DEPARTMENTS ||--o{ DOCTORS : contains
  DOCTORS ||--o{ DOCTOR_SLOTS : publishes
  PATIENTS ||--o{ APPOINTMENTS : books
  DOCTORS ||--o{ APPOINTMENTS : attends
  DOCTOR_SLOTS ||--o{ APPOINTMENTS : reserves
  PATIENTS ||--o{ WAITLIST : joins
  DOCTORS ||--o{ WAITLIST : receives
  DOCTOR_SLOTS o|--o{ WAITLIST : offered
  USERS ||--o{ NOTIFICATIONS : receives
  USERS { int id PK string name string email UK string password_hash string role }
  PATIENTS { int id PK int user_id FK int age string gender }
  DOCTORS { int id PK int user_id FK int department_id FK string specialization }
  DEPARTMENTS { int id PK string name UK }
  DOCTOR_SLOTS { int id PK int doctor_id FK date slot_date string start_time string end_time }
  APPOINTMENTS { int id PK int patient_id FK int doctor_id FK int slot_id FK string status int queue_position }
  WAITLIST { int id PK int patient_id FK int doctor_id FK date desired_date string status int offered_slot_id FK datetime offer_expires_at }
  NOTIFICATIONS { int id PK int user_id FK string message boolean is_read }
```
