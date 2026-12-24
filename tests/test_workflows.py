"""Service-level tests for queue, waitlist and data-integrity workflows."""
import os, tempfile, unittest
from datetime import date, timedelta
import app

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.old_db=app.DB
        f=tempfile.NamedTemporaryFile(delete=False); f.close(); self.temp_path=f.name; app.DB=__import__('pathlib').Path(f.name)
        app.init_db(); app.migrate_db()
        with app.connect() as c:
            c.execute("INSERT INTO departments(name) VALUES('General Medicine')")
            for i in range(1,5):
                uid=c.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,'patient')",(f'Patient {i}',f'p{i}@test.local',app.pw_hash('Password123'))).lastrowid
                c.execute('INSERT INTO patients(user_id,age) VALUES(?,?)',(uid,30+i))
            du=c.execute("INSERT INTO users(name,email,password_hash,role) VALUES('Doctor','doc@test.local',?,'doctor')",(app.pw_hash('Password123'),)).lastrowid
            self.did=c.execute("INSERT INTO doctors(user_id,department_id,specialization) VALUES(?,1,'General')",(du,)).lastrowid
            day=(date.today()+timedelta(days=1)).isoformat()
            for h in ('09:00','09:30','10:00'):
                c.execute('INSERT INTO doctor_slots(doctor_id,slot_date,start_time,end_time) VALUES(?,?,?,?)',(self.did,day,h,'11:00'))
            self.day=day
            c.execute("INSERT INTO appointments(patient_id,doctor_id,slot_id,status,queue_position) VALUES(1,?,1,'confirmed',1)",(self.did,))
            c.execute("INSERT INTO appointments(patient_id,doctor_id,slot_id,status,queue_position) VALUES(2,?,2,'confirmed',2)",(self.did,))
            c.execute("INSERT INTO waitlist(patient_id,doctor_id,desired_date,status) VALUES(3,?,?,'waiting')",(self.did,day))
    def tearDown(self):
        app.DB=self.old_db
        try: os.unlink(str(__import__('pathlib').Path(self.old_db).parent / 'unused'))
        except Exception: pass
        # The temporary database is captured from the active path before restoring.
        # SQLite files are closed at every context boundary.
        try: os.unlink(self.temp_path)
        except Exception: pass

    def test_waitlist_offer_has_expiry_and_notifies_patient(self):
        with app.connect() as c:
            wid=app.offer_next(c,self.did,self.day,1)
            row=c.execute('SELECT * FROM waitlist WHERE id=?',(wid,)).fetchone()
            self.assertEqual(row['status'],'offered')
            self.assertIsNotNone(row['offer_expires_at'])
            self.assertEqual(c.execute('SELECT COUNT(*) FROM notifications').fetchone()[0],1)

    def test_expired_offer_passes_to_next_patient(self):
        with app.connect() as c:
            c.execute("INSERT INTO waitlist(patient_id,doctor_id,desired_date,status) VALUES(4,?,?,'waiting')",(self.did,self.day))
            app.offer_next(c,self.did,self.day,1)
            c.execute("UPDATE waitlist SET offer_expires_at='2000-01-01T00:00:00' WHERE status='offered'")
            app.expire_offers(c)
            statuses=[r['status'] for r in c.execute('SELECT status FROM waitlist ORDER BY id')]
            self.assertEqual(statuses,['expired','offered'])

    def test_queue_is_recalculated_after_completion(self):
        with app.connect() as c:
            c.execute("UPDATE appointments SET status='completed' WHERE id=1")
            app.requeue_day(c,self.did,self.day)
            q=c.execute('SELECT queue_position FROM appointments WHERE id=2').fetchone()[0]
            self.assertEqual(q,1)

    def test_slot_can_be_rebooked_after_cancellation(self):
        with app.connect() as c:
            c.execute("UPDATE appointments SET status='cancelled' WHERE id=1")
            c.execute("INSERT INTO appointments(patient_id,doctor_id,slot_id,status) VALUES(3,?,1,'confirmed')",(self.did,))
            self.assertEqual(c.execute("SELECT COUNT(*) FROM appointments WHERE slot_id=1 AND status='confirmed'").fetchone()[0],1)

    def test_overlapping_slots_are_detectable(self):
        with app.connect() as c:
            overlap=c.execute('SELECT 1 FROM doctor_slots WHERE doctor_id=? AND slot_date=? AND start_time<? AND end_time>?',(self.did,self.day,'09:45','09:15')).fetchone()
            self.assertIsNotNone(overlap)

if __name__=='__main__': unittest.main()
