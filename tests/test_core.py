import sqlite3, unittest, tempfile, os, hashlib, secrets

def make_hash(pw,salt='test-salt'):
    return salt+'$'+hashlib.pbkdf2_hmac('sha256',pw.encode(),salt.encode(),180000).hex()

class MediFlowCoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.NamedTemporaryFile(delete=False); self.tmp.close()
        self.db=sqlite3.connect(self.tmp.name); self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''CREATE TABLE slots(id INTEGER PRIMARY KEY); CREATE TABLE appointments(id INTEGER PRIMARY KEY,patient_id INTEGER,slot_id INTEGER,status TEXT); CREATE UNIQUE INDEX one_active ON appointments(slot_id) WHERE status='confirmed';''')
        self.db.execute('INSERT INTO slots VALUES(1)')
    def tearDown(self): self.db.close(); os.unlink(self.tmp.name)
    def test_password_hash_is_salted_and_repeatable(self):
        h=make_hash('Secret123'); salt,digest=h.split('$'); self.assertEqual(len(digest),64); self.assertEqual(make_hash('Secret123',salt),h)
    def test_duplicate_confirmed_slot_rejected(self):
        self.db.execute("INSERT INTO appointments(patient_id,slot_id,status) VALUES(1,1,'confirmed')")
        with self.assertRaises(sqlite3.IntegrityError): self.db.execute("INSERT INTO appointments(patient_id,slot_id,status) VALUES(2,1,'confirmed')")
    def test_cancelled_slot_can_be_rebooked(self):
        self.db.execute("INSERT INTO appointments(patient_id,slot_id,status) VALUES(1,1,'cancelled')")
        self.db.execute("INSERT INTO appointments(patient_id,slot_id,status) VALUES(2,1,'confirmed')")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM appointments WHERE status='confirmed'").fetchone()[0],1)

if __name__=='__main__': unittest.main()
