# MediFlow portfolio demonstration walkthrough

Use only the supplied synthetic accounts and sample data.

## 1. Patient journey
1. Sign in as `patient1@mediflow.test` / `Patient@123`.
2. Open **Find doctors**, filter a department and choose a doctor.
3. Select an available date/time and book.
4. Open **My appointments** and show the queue position.
5. Open **Live queue** and explain the 15-minute estimate and 15-second refresh.
6. Join a waitlist for another date; explain that released slots are offered in FIFO order and expire after 10 minutes.
7. Demonstrate cancellation and rescheduling.

## 2. Doctor journey
1. Sign out and sign in as `doctor1@mediflow.test` / `Doctor@123`.
2. Open **Appointments** and mark a confirmed visit completed or no-show.
3. Open **Patient queue** and show the recalculated queue.
4. Open **My schedule** and add, edit or remove an unbooked slot.
5. Open **No-show estimates** to show the staff-only prediction page. If there is not enough doctor-specific synthetic history, the page explains that the model cannot yet train for that doctor.

## 3. Administrator journey
1. Sign in as `admin@mediflow.test` / `Admin@123`.
2. Show hospital totals and department distribution.
3. Open **Users & access** to create, edit or deactivate a patient/staff account.
4. Open **Doctors** and **Departments** to demonstrate CRUD.
5. Open **Doctor slots** to create, edit or delete unbooked availability.
6. Open **Appointments** to create a booking for a patient, update outcomes or cancel a record.
7. Open **Waitlist** to review and remove entries.
8. Open **Notification centre** to send an individual or broadcast notification.
9. Open **Analytics & reports** and **No-show estimates**.

## 4. Technical talking points
- Why SQLite partial unique indexes protect active slot bookings.
- Why cancelled appointments remain in history but no longer reserve a slot.
- How a transaction protects rescheduling and waitlist claims.
- Why role checks happen on the server, not just by hiding navigation items.
- How CSRF tokens accompany authenticated state-changing API requests.
- Why the ML result is a low-confidence synthetic demonstration and must not determine access to care.
- Why the standard-library HTTP server is local-demo only and must be replaced for production.
