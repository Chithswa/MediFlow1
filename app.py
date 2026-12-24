"""MediFlow: standard-library Python web server. Run: python app.py"""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
from pathlib import Path
import sqlite3, json, hashlib, secrets, os, mimetypes, threading, time
from datetime import datetime, date, timedelta, timezone

ROOT = Path(__file__).resolve().parent
DB = Path(os.getenv('MEDIFLOW_DB', str(ROOT / 'database' / 'mediflow.db')))
STATIC = ROOT / 'frontend'
HOST = os.getenv('HOST', '127.0.0.1')
PORT = int(os.getenv('PORT', '8000'))
PRODUCTION = os.getenv('PRODUCTION', '0').lower() in ('1', 'true', 'yes')
SESSIONS, LOCK = {}, threading.RLock()

SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('admin','doctor','patient')), phone TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS departments(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, description TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS doctors(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE RESTRICT, department_id INTEGER NOT NULL REFERENCES departments(id) ON DELETE RESTRICT, specialization TEXT NOT NULL, experience INTEGER NOT NULL DEFAULT 0, consultation_fee REAL NOT NULL DEFAULT 0, bio TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS patients(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE RESTRICT, age INTEGER, gender TEXT DEFAULT '', address TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS doctor_slots(id INTEGER PRIMARY KEY, doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE, slot_date TEXT NOT NULL, start_time TEXT NOT NULL, end_time TEXT NOT NULL, is_available INTEGER NOT NULL DEFAULT 1, UNIQUE(doctor_id,slot_date,start_time));
CREATE TABLE IF NOT EXISTS appointments(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT, doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE RESTRICT, slot_id INTEGER NOT NULL REFERENCES doctor_slots(id) ON DELETE RESTRICT, status TEXT NOT NULL DEFAULT 'confirmed' CHECK(status IN ('confirmed','completed','cancelled','no_show')), reason TEXT DEFAULT '', queue_position INTEGER, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking_per_slot ON appointments(slot_id) WHERE status='confirmed';
CREATE UNIQUE INDEX IF NOT EXISTS one_active_patient_slot ON appointments(patient_id,slot_id) WHERE status='confirmed';
CREATE TABLE IF NOT EXISTS waitlist(id INTEGER PRIMARY KEY, patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE, doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE, desired_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'waiting' CHECK(status IN ('waiting','offered','accepted','declined','expired')), offered_slot_id INTEGER REFERENCES doctor_slots(id) ON DELETE SET NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, message TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_slots_date ON doctor_slots(slot_date,doctor_id);
CREATE INDEX IF NOT EXISTS idx_appointments_status ON appointments(status,slot_id);
'''

class ClosingConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc, tb):
        try: return super().__exit__(exc_type, exc, tb)
        finally: self.close()

def connect():
    c=sqlite3.connect(DB, timeout=10, factory=ClosingConnection); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON'); return c

def pw_hash(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', pw.encode(), salt.encode(), 180000).hex()
    return f'{salt}${digest}'

def verify(pw, stored):
    try:
        salt, digest = stored.split('$',1)
        return secrets.compare_digest(pw_hash(pw,salt).split('$',1)[1], digest)
    except Exception: return False

def init_db():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with connect() as c: c.executescript(SCHEMA)

def migrate_db():
    """Idempotent migrations; also upgrades databases created by earlier MediFlow versions."""
    with connect() as c:
        c.execute('PRAGMA foreign_keys=OFF')
        # Older project databases did not have users.active. Login and admin
        # account-management queries rely on this flag, so add it in place
        # instead of forcing the user to delete their existing database.
        user_cols={r['name'] for r in c.execute('PRAGMA table_info(users)')}
        if 'active' not in user_cols:
            c.execute('ALTER TABLE users ADD COLUMN active INTEGER NOT NULL DEFAULT 1')
        if 'created_at' not in user_cols:
            c.execute('ALTER TABLE users ADD COLUMN created_at TEXT')
            c.execute("UPDATE users SET created_at=CURRENT_TIMESTAMP WHERE created_at IS NULL")
        cols={r['name'] for r in c.execute('PRAGMA table_info(waitlist)')}
        if 'offer_expires_at' not in cols:
            c.execute('ALTER TABLE waitlist ADD COLUMN offer_expires_at TEXT')
        if 'updated_at' not in cols:
            c.execute('ALTER TABLE waitlist ADD COLUMN updated_at TEXT')
        appt_schema=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='appointments'").fetchone()
        if appt_schema and 'UNIQUE(patient_id,slot_id)' in appt_schema['sql'].replace(' ',''):
            c.execute('DROP INDEX IF EXISTS one_active_booking_per_slot')
            c.execute("""CREATE TABLE appointments_new(
                id INTEGER PRIMARY KEY,
                patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE RESTRICT,
                doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE RESTRICT,
                slot_id INTEGER NOT NULL REFERENCES doctor_slots(id) ON DELETE RESTRICT,
                status TEXT NOT NULL DEFAULT 'confirmed' CHECK(status IN ('confirmed','completed','cancelled','no_show')),
                reason TEXT DEFAULT '', queue_position INTEGER,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
            c.execute('INSERT INTO appointments_new(id,patient_id,doctor_id,slot_id,status,reason,queue_position,created_at) SELECT id,patient_id,doctor_id,slot_id,status,reason,queue_position,created_at FROM appointments')
            c.execute('DROP TABLE appointments')
            c.execute('ALTER TABLE appointments_new RENAME TO appointments')
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active_booking_per_slot ON appointments(slot_id) WHERE status='confirmed'")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active_patient_slot ON appointments(patient_id,slot_id) WHERE status='confirmed'")
        c.execute('CREATE INDEX IF NOT EXISTS idx_waitlist_offer ON waitlist(status,offer_expires_at)')
        c.execute('PRAGMA foreign_keys=ON')

def seed():
    with connect() as c:
        if c.execute('SELECT COUNT(*) FROM users').fetchone()[0]: return
        depts=['Cardiology','Neurology','Orthopedics','Pediatrics','Dermatology','General Medicine']
        for d in depts: c.execute('INSERT INTO departments(name,description) VALUES(?,?)',(d,f'{d} department'))
        if PRODUCTION:
            # Never create publicly known demo credentials on a deployed instance.
            admin_email=os.getenv('ADMIN_EMAIL','').strip().lower()
            admin_password=os.getenv('ADMIN_PASSWORD','')
            admin_name=os.getenv('ADMIN_NAME','MediFlow Administrator').strip() or 'MediFlow Administrator'
            if not admin_email or len(admin_password) < 14:
                raise RuntimeError('Set ADMIN_EMAIL and ADMIN_PASSWORD (at least 14 characters) in the hosting environment before first startup.')
            c.execute('INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)',(admin_name,admin_email,pw_hash(admin_password),'admin'))
            print('Production database initialized with the configured administrator; add doctors and patients through the admin dashboard.')
            return
        c.execute('INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)',('MediFlow Admin','admin@mediflow.test',pw_hash('Admin@123'),'admin'))
        for i in range(10):
            name=f'Dr. { ["Aarav Sharma","Meera Rao","Vikram Nair","Ananya Iyer","Rohan Das","Kavya Menon","Arjun Patel","Nisha Shetty","Rahul Verma","Sara Khan"][i] }'
            email=f'doctor{i+1}@mediflow.test'
            cur=c.execute('INSERT INTO users(name,email,password_hash,role,phone) VALUES(?,?,?,?,?)',(name,email,pw_hash('Doctor@123'),'doctor',f'90000000{i:02d}'))
            c.execute('INSERT INTO doctors(user_id,department_id,specialization,experience,consultation_fee,bio) VALUES(?,?,?,?,?,?)',(cur.lastrowid,(i%len(depts))+1,depts[i%len(depts)],4+i,500+i*50,f'Experienced {depts[i%len(depts)].lower()} specialist.'))
        for i in range(20):
            cur=c.execute('INSERT INTO users(name,email,password_hash,role,phone) VALUES(?,?,?,?,?)',(f'Patient {i+1}',f'patient{i+1}@mediflow.test',pw_hash('Patient@123'),'patient',f'98880000{i:02d}'))
            c.execute('INSERT INTO patients(user_id,age,gender,address) VALUES(?,?,?,?)',(cur.lastrowid,20+i%45,'Not specified','Udupi, Karnataka'))
        today=date.today()
        for d in range(7):
            day=(today+timedelta(days=d)).isoformat()
            for doc in range(1,11):
                for h in (9,10,11,14,15,16):
                    c.execute('INSERT OR IGNORE INTO doctor_slots(doctor_id,slot_date,start_time,end_time) VALUES(?,?,?,?)',(doc,day,f'{h:02d}:00',f'{h:02d}:30'))
        slots=c.execute('SELECT id,doctor_id FROM doctor_slots WHERE slot_date=? ORDER BY id LIMIT 12',(today.isoformat(),)).fetchall()
        for i,s in enumerate(slots[:8]):
            c.execute('INSERT INTO appointments(patient_id,doctor_id,slot_id,status,reason,queue_position) VALUES(?,?,?,?,?,?)',(i+1,s['doctor_id'],s['id'],'confirmed','Routine consultation',i+1))
        # Synthetic historical outcomes make the optional staff ML demonstration trainable.
        c.execute("UPDATE appointments SET status='completed',queue_position=NULL WHERE id IN (1,2,3,4)")
        c.execute("UPDATE appointments SET status='no_show',queue_position=NULL WHERE id IN (5,6)")
        c.execute("INSERT INTO waitlist(patient_id,doctor_id,desired_date,status) VALUES(1,1,?,'waiting')",(today.isoformat(),))
        c.execute('INSERT INTO notifications(user_id,message) VALUES(?,?)',(2,'Welcome to MediFlow. Your doctor dashboard is ready.'))

def rowdict(r): return dict(r) if r else None

def user_for(handler):
    sid=handler.cookies().get('mf_session')
    return SESSIONS.get(sid)

def require(handler, roles=None):
    u=user_for(handler)
    if not u: handler.send_json({'error':'Authentication required'},401); return None
    if roles and u['role'] not in roles: handler.send_json({'error':'Forbidden'},403); return None
    return u

def offer_next(c, doctor_id, desired_date, slot_id):
    """Offer one released slot to the next eligible patient; 10-minute claim window."""
    w=c.execute("SELECT w.* FROM waitlist w WHERE w.doctor_id=? AND w.desired_date=? AND w.status='waiting' AND NOT EXISTS(SELECT 1 FROM appointments a JOIN doctor_slots s ON s.id=a.slot_id WHERE a.patient_id=w.patient_id AND a.doctor_id=w.doctor_id AND s.slot_date=w.desired_date AND a.status='confirmed') ORDER BY w.created_at,w.id LIMIT 1",(doctor_id,desired_date)).fetchone()
    if not w: return None
    expiry=(datetime.now(timezone.utc)+timedelta(minutes=10)).isoformat(timespec='seconds')
    c.execute("UPDATE waitlist SET status='offered',offered_slot_id=?,offer_expires_at=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",(slot_id,expiry,w['id']))
    uid=c.execute('SELECT user_id FROM patients WHERE id=?',(w['patient_id'],)).fetchone()['user_id']
    c.execute('INSERT INTO notifications(user_id,message) VALUES(?,?)',(uid,f'A slot is available for {desired_date}. Accept waitlist offer #{w["id"]} within 10 minutes.'))
    return w['id']

def expire_offers(c):
    now=datetime.now(timezone.utc).isoformat(timespec='seconds')
    expired=c.execute("SELECT * FROM waitlist WHERE status='offered' AND offer_expires_at IS NOT NULL AND offer_expires_at<=?",(now,)).fetchall()
    for w in expired:
        c.execute("UPDATE waitlist SET status='expired',updated_at=CURRENT_TIMESTAMP WHERE id=?",(w['id'],))
        if w['offered_slot_id']:
            offer_next(c,w['doctor_id'],w['desired_date'],w['offered_slot_id'])

def requeue_day(c, doctor_id, day):
    rows=c.execute("SELECT a.id FROM appointments a JOIN doctor_slots s ON s.id=a.slot_id WHERE a.doctor_id=? AND s.slot_date=? AND a.status='confirmed' ORDER BY s.start_time,a.id",(doctor_id,day)).fetchall()
    for i,r in enumerate(rows,1): c.execute('UPDATE appointments SET queue_position=? WHERE id=?',(i,r['id']))

def no_show_predictions(c, doctor_user_id=None):
    """Optional staff-only synthetic-data ML demo. Predictions never affect access or booking."""
    extra=' AND d.user_id=?' if doctor_user_id else ''
    rows=c.execute("SELECT a.id,a.status,s.start_time,CAST(strftime('%w',s.slot_date) AS INTEGER) weekday,p.age FROM appointments a JOIN doctor_slots s ON s.id=a.slot_id JOIN patients p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id WHERE a.status IN ('completed','no_show','confirmed')"+extra,((doctor_user_id,) if doctor_user_id else ())).fetchall()
    if len(rows)<8: return {'available':False,'message':'At least 8 historical demonstration appointments are required.','predictions':[]}
    try:
        from sklearn.ensemble import RandomForestClassifier
        from sklearn.model_selection import train_test_split
        from sklearn.metrics import accuracy_score,precision_score,recall_score,f1_score
        X=[[int(r['start_time'][:2]),int(r['weekday'] or 0),int(r['age'] or 35)] for r in rows if r['status'] in ('completed','no_show')]
        y=[1 if r['status']=='no_show' else 0 for r in rows if r['status'] in ('completed','no_show')]
        if len(set(y))<2 or len(y)<6: return {'available':False,'message':'Synthetic training data needs both completed and no-show examples.','predictions':[]}
        Xtr,Xte,ytr,yte=train_test_split(X,y,test_size=.3,random_state=42,stratify=y)
        model=RandomForestClassifier(n_estimators=80,random_state=42,class_weight='balanced').fit(Xtr,ytr)
        metrics={'accuracy':round(accuracy_score(yte,model.predict(Xte)),3),'precision':round(precision_score(yte,model.predict(Xte),zero_division=0),3),'recall':round(recall_score(yte,model.predict(Xte),zero_division=0),3),'f1':round(f1_score(yte,model.predict(Xte),zero_division=0),3)}
        upcoming=c.execute("SELECT a.id,pu.name patient,du.name doctor,s.slot_date,s.start_time,p.age,CAST(strftime('%w',s.slot_date) AS INTEGER) weekday FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN users pu ON pu.id=p.user_id JOIN doctors d ON d.id=a.doctor_id JOIN users du ON du.id=d.user_id JOIN doctor_slots s ON s.id=a.slot_id WHERE a.status='confirmed'"+extra+" ORDER BY s.slot_date,s.start_time",((doctor_user_id,) if doctor_user_id else ())).fetchall()
        pred=[]
        for r in upcoming:
            prob=float(model.predict_proba([[int(r['start_time'][:2]),int(r['weekday'] or 0),int(r['age'] or 35)]])[0][1])
            pred.append({'appointment_id':r['id'],'patient':r['patient'],'doctor':r['doctor'],'date':r['slot_date'],'time':r['start_time'],'estimated_no_show_probability':round(prob,3),'label':'Higher estimate' if prob>=.5 else 'Lower estimate'})
        return {'available':True,'metrics':metrics,'predictions':pred,'disclaimer':'Demonstration estimate trained on synthetic data. Never use to deny, delay or restrict care.'}
    except ImportError: return {'available':False,'message':'Install optional scikit-learn to enable the prediction demonstration.','predictions':[]}

class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*a,**kw): super().__init__(*a,directory=str(STATIC),**kw)
    def log_message(self,*a): pass
    def end_headers(self):
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','same-origin')
        self.send_header('X-Frame-Options','DENY')
        super().end_headers()
    def cookies(self):
        out={}
        for part in self.headers.get('Cookie','').split(';'):
            if '=' in part:
                k,v=part.strip().split('=',1); out[k]=v
        return out
    def body(self):
        n=int(self.headers.get('Content-Length','0') or 0)
        if n>1_000_000: raise ValueError('Request too large')
        raw=self.rfile.read(n) if n else b'{}'
        return json.loads(raw or b'{}')
    def send_json(self,data,status=200):
        raw=json.dumps(data,default=str).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        p=urlparse(self.path); path=p.path
        if path.startswith('/api/'):
            self.api_get(path,parse_qs(p.query)); return
        if path=='/': self.path='/index.html'
        return super().do_GET()
    def do_POST(self): self.api_write('POST')
    def do_PUT(self): self.api_write('PUT')
    def do_DELETE(self): self.api_write('DELETE')
    def api_get(self,path,q):
        u=user_for(self)
        try:
            with connect() as c:
                expire_offers(c)
                if path=='/api/me': return self.send_json({'user':u,'csrf':(SESSIONS.get(self.cookies().get('mf_session'),{}).get('csrf') if u else None)})
                if path=='/api/doctors':
                    rows=c.execute('SELECT d.id,u.name,u.email,u.phone,d.specialization,d.experience,d.consultation_fee,d.bio,dp.name department FROM doctors d JOIN users u ON u.id=d.user_id JOIN departments dp ON dp.id=d.department_id WHERE u.active=1 ORDER BY u.name').fetchall(); return self.send_json([dict(x) for x in rows])
                if path=='/api/departments': return self.send_json([dict(x) for x in c.execute('SELECT * FROM departments ORDER BY name')])
                if path=='/api/slots':
                    doctor=int(q.get('doctor_id',[0])[0] or 0); day=q.get('date',[date.today().isoformat()])[0]
                    rows=c.execute("SELECT s.*,d.id doctor_id,u.name doctor_name,CASE WHEN a.id IS NULL THEN 1 ELSE 0 END available FROM doctor_slots s JOIN doctors d ON d.id=s.doctor_id JOIN users u ON u.id=d.user_id LEFT JOIN appointments a ON a.slot_id=s.id AND a.status='confirmed' WHERE s.slot_date=? AND (?=0 OR s.doctor_id=?) ORDER BY s.start_time",(day,doctor,doctor)).fetchall(); return self.send_json([dict(x) for x in rows])
                if path=='/api/appointments':
                    if not u: return self.send_json({'error':'Authentication required'},401)
                    sql="SELECT a.*,puser.name patient_name,du.name doctor_name,s.slot_date,s.start_time,s.end_time,dp.name department FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN users puser ON puser.id=p.user_id JOIN doctors d ON d.id=a.doctor_id JOIN users du ON du.id=d.user_id JOIN doctor_slots s ON s.id=a.slot_id JOIN departments dp ON dp.id=d.department_id"
                    if u['role']=='patient': sql+=' WHERE p.user_id=?'; args=(u['id'],)
                    elif u['role']=='doctor': sql+=' WHERE d.user_id=?'; args=(u['id'],)
                    else: args=()
                    rows=c.execute(sql+' ORDER BY s.slot_date DESC,s.start_time',args).fetchall(); return self.send_json([dict(x) for x in rows])
                if path=='/api/queue':
                    if not u: return self.send_json({'error':'Authentication required'},401)
                    sql="SELECT a.id,a.queue_position,a.status,s.slot_date,s.start_time,du.name doctor_name,puser.name patient_name FROM appointments a JOIN doctor_slots s ON s.id=a.slot_id JOIN doctors d ON d.id=a.doctor_id JOIN users du ON du.id=d.user_id JOIN patients p ON p.id=a.patient_id JOIN users puser ON puser.id=p.user_id WHERE a.status='confirmed'"
                    args=()
                    if u['role']=='patient': sql+=' AND p.user_id=?'; args=(u['id'],)
                    elif u['role']=='doctor': sql+=' AND d.user_id=?'; args=(u['id'],)
                    rows=c.execute(sql+' ORDER BY s.slot_date,s.start_time,a.queue_position',args).fetchall(); result=[]
                    for x in rows:
                        z=dict(x); z['estimated_wait_minutes']=max(0,(z.get('queue_position') or 1)-1)*15; result.append(z)
                    return self.send_json(result)
                if path=='/api/waitlist':
                    if not u: return self.send_json({'error':'Authentication required'},401)
                    sql='SELECT w.*,pu.name patient_name,du.name doctor_name FROM waitlist w JOIN patients p ON p.id=w.patient_id JOIN users pu ON pu.id=p.user_id JOIN doctors d ON d.id=w.doctor_id JOIN users du ON du.id=d.user_id'; args=()
                    if u['role']=='patient': sql+=' WHERE p.user_id=?'; args=(u['id'],)
                    elif u['role']=='doctor': sql+=' WHERE d.user_id=?'; args=(u['id'],)
                    return self.send_json([dict(x) for x in c.execute(sql+' ORDER BY w.created_at DESC',args)])
                if path=='/api/notifications':
                    if not u: return self.send_json({'error':'Authentication required'},401)
                    return self.send_json([dict(x) for x in c.execute('SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC',(u['id'],))])
                if path=='/api/admin/summary':
                    if not require(self,['admin']): return
                    counts={k:c.execute(v).fetchone()[0] for k,v in {'users':'SELECT COUNT(*) FROM users','doctors':'SELECT COUNT(*) FROM doctors','patients':'SELECT COUNT(*) FROM patients','appointments':'SELECT COUNT(*) FROM appointments','completed':"SELECT COUNT(*) FROM appointments WHERE status='completed'",'cancelled':"SELECT COUNT(*) FROM appointments WHERE status='cancelled'",'no_show':"SELECT COUNT(*) FROM appointments WHERE status='no_show'"}.items()}
                    counts['departments']=[dict(x) for x in c.execute('SELECT dp.name,COUNT(a.id) total FROM departments dp LEFT JOIN doctors d ON d.department_id=dp.id LEFT JOIN appointments a ON a.doctor_id=d.id GROUP BY dp.id ORDER BY total DESC')]
                    counts['recent']=[dict(x) for x in c.execute("SELECT a.id,a.status,pu.name patient,du.name doctor,s.slot_date,s.start_time FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN users pu ON pu.id=p.user_id JOIN doctors d ON d.id=a.doctor_id JOIN users du ON du.id=d.user_id JOIN doctor_slots s ON s.id=a.slot_id ORDER BY a.id DESC LIMIT 8")]
                    return self.send_json(counts)
                if path=='/api/admin/doctors':
                    if not require(self,['admin']): return
                    return self.send_json([dict(x) for x in c.execute('SELECT d.id,d.user_id,u.name,u.email,u.phone,u.active,d.department_id,dp.name department,d.specialization,d.experience,d.consultation_fee,d.bio FROM doctors d JOIN users u ON u.id=d.user_id JOIN departments dp ON dp.id=d.department_id ORDER BY u.name')])
                if path=='/api/admin/users':
                    if not require(self,['admin']): return
                    return self.send_json([dict(x) for x in c.execute('SELECT id,name,email,role,phone,active,created_at,(SELECT id FROM patients WHERE user_id=users.id) patient_id FROM users ORDER BY id DESC')])
                if path=='/api/admin/departments':
                    if not require(self,['admin']): return
                    return self.send_json([dict(x) for x in c.execute('SELECT * FROM departments ORDER BY id DESC')])
                if path=='/api/doctor/slots':
                    if not require(self,['doctor']): return
                    did=c.execute('SELECT id FROM doctors WHERE user_id=?',(u['id'],)).fetchone()['id']
                    return self.send_json([dict(x) for x in c.execute("SELECT s.*,CASE WHEN a.id IS NULL THEN 1 ELSE 0 END available FROM doctor_slots s LEFT JOIN appointments a ON a.slot_id=s.id AND a.status='confirmed' WHERE s.doctor_id=? ORDER BY s.slot_date,s.start_time",(did,))])
                if path=='/api/admin/analytics':
                    if not require(self,['admin']): return
                    byday=[dict(x) for x in c.execute("SELECT s.slot_date day,COUNT(*) total FROM appointments a JOIN doctor_slots s ON s.id=a.slot_id GROUP BY s.slot_date ORDER BY day DESC LIMIT 30")]
                    workload=[dict(x) for x in c.execute("SELECT u.name doctor,COUNT(a.id) total FROM doctors d JOIN users u ON u.id=d.user_id LEFT JOIN appointments a ON a.doctor_id=d.id GROUP BY d.id ORDER BY total DESC")]
                    return self.send_json({'daily':list(reversed(byday)),'workload':workload})
                if path=='/api/admin/notifications':
                    if not require(self,['admin']): return
                    return self.send_json([dict(x) for x in c.execute('SELECT n.*,u.name user_name,u.email FROM notifications n JOIN users u ON u.id=n.user_id ORDER BY n.id DESC LIMIT 250')])
                if path=='/api/admin/predictions':
                    if not require(self,['admin','doctor']): return
                    return self.send_json(no_show_predictions(c,u['id'] if u['role']=='doctor' else None))
                return self.send_json({'error':'Not found'},404)
        except Exception as e: return self.send_json({'error':str(e)},400)
    def api_write(self,method):
        path=urlparse(self.path).path
        try: data=self.body()
        except Exception as e: return self.send_json({'error':str(e)},400)
        try:
            with LOCK, connect() as c:
                if path=='/api/register' and method=='POST':
                    name=data.get('name','').strip(); email=data.get('email','').strip().lower(); pw=data.get('password','')
                    if not name or '@' not in email or len(pw)<14: return self.send_json({'error':'Enter a name, valid email and password of at least 14 characters'},400)
                    cur=c.execute("INSERT INTO users(name,email,password_hash,role,phone) VALUES(?,?,?,'patient',?)",(name,email,pw_hash(pw),data.get('phone','')))
                    c.execute('INSERT INTO patients(user_id,age,gender,address) VALUES(?,?,?,?)',(cur.lastrowid,data.get('age'),data.get('gender',''),data.get('address','')))
                    return self.send_json({'message':'Registration successful'},201)
                if path=='/api/login' and method=='POST':
                    r=c.execute('SELECT * FROM users WHERE email=? AND active=1',(data.get('email','').lower(),)).fetchone()
                    if not r or not verify(data.get('password',''),r['password_hash']): return self.send_json({'error':'Invalid email or password'},401)
                    sid=secrets.token_urlsafe(32); SESSIONS[sid]={'id':r['id'],'name':r['name'],'email':r['email'],'role':r['role'],'csrf':secrets.token_urlsafe(24)}
                    self.send_response(200); self.send_header('Content-Type','application/json'); self.send_header('Set-Cookie',f'mf_session={sid}; HttpOnly; SameSite=Lax; Path=/'+('; Secure' if os.getenv('PRODUCTION','').lower() in ('1','true','yes') else '')); raw=json.dumps({'message':'Login successful','csrf':SESSIONS[sid]['csrf']}).encode(); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw); return
                if path=='/api/logout' and method=='POST':
                    sid=self.cookies().get('mf_session'); SESSIONS.pop(sid,None); self.send_response(200); self.send_header('Set-Cookie','mf_session=; Max-Age=0; HttpOnly; SameSite=Lax; Path=/'); self.send_header('Content-Type','application/json'); self.end_headers(); self.wfile.write(b'{"message":"Logged out"}'); return
                u=require(self)
                if not u: return
                if self.headers.get('X-CSRF-Token') != SESSIONS.get(self.cookies().get('mf_session'),{}).get('csrf'):
                    return self.send_json({'error':'Invalid CSRF token. Refresh and try again.'},403)
                if path=='/api/appointments' and method=='POST':
                    if u['role']!='patient': return self.send_json({'error':'Patients only'},403)
                    p=c.execute('SELECT id FROM patients WHERE user_id=?',(u['id'],)).fetchone(); slot=int(data.get('slot_id',0))
                    s=c.execute('SELECT * FROM doctor_slots WHERE id=? AND is_available=1',(slot,)).fetchone()
                    if not s: return self.send_json({'error':'Slot unavailable'},409)
                    if s['slot_date']<date.today().isoformat(): return self.send_json({'error':'Cannot book a past slot'},400)
                    q=c.execute("SELECT COALESCE(MAX(queue_position),0)+1 FROM appointments WHERE doctor_id=? AND slot_id IN (SELECT id FROM doctor_slots WHERE slot_date=?) AND status='confirmed'",(s['doctor_id'],s['slot_date'])).fetchone()[0]
                    cur=c.execute("INSERT INTO appointments(patient_id,doctor_id,slot_id,reason,queue_position) VALUES(?,?,?,?,?)",(p['id'],s['doctor_id'],slot,data.get('reason',''),q))
                    c.execute('INSERT INTO notifications(user_id,message) VALUES(?,?)',(u['id'],f'Appointment #{cur.lastrowid} confirmed for {s["slot_date"]} at {s["start_time"]}.'))
                    return self.send_json({'message':'Appointment booked','id':cur.lastrowid,'queue_position':q},201)
                if path.startswith('/api/appointments/'):
                    aid=int(path.rsplit('/',1)[1]); a=c.execute('SELECT a.*,p.user_id patient_user,d.user_id doctor_user FROM appointments a JOIN patients p ON p.id=a.patient_id JOIN doctors d ON d.id=a.doctor_id WHERE a.id=?',(aid,)).fetchone()
                    if not a: return self.send_json({'error':'Appointment not found'},404)
                    if method=='DELETE':
                        if u['role'] not in ('admin','patient') or (u['role']=='patient' and a['patient_user']!=u['id']): return self.send_json({'error':'Forbidden'},403)
                        if a['status']!='confirmed': return self.send_json({'error':'Only confirmed appointments can be cancelled'},409)
                        c.execute("UPDATE appointments SET status='cancelled',queue_position=NULL WHERE id=?",(aid,)); c.execute('INSERT INTO notifications(user_id,message) VALUES(?,?)',(a['patient_user'],f'Appointment #{aid} cancelled.'))
                        # Offer released slot to first waiting patient; accept action remains explicit.
                        slotday=c.execute('SELECT slot_date FROM doctor_slots WHERE id=?',(a['slot_id'],)).fetchone()['slot_date']
                        offer_next(c,a['doctor_id'],slotday,a['slot_id'])
                        requeue_day(c,a['doctor_id'],slotday)
                        return self.send_json({'message':'Cancelled; released slot offered to the next eligible waitlist patient'})
                    if method=='PUT' and data.get('action')=='reschedule':
                        if u['role']!='patient' or a['patient_user']!=u['id']: return self.send_json({'error':'Only the appointment owner can reschedule'},403)
                        if a['status']!='confirmed': return self.send_json({'error':'Only confirmed appointments can be rescheduled'},409)
                        ns=c.execute('SELECT * FROM doctor_slots WHERE id=? AND is_available=1',(int(data.get('slot_id',0)),)).fetchone()
                        if not ns or ns['slot_date']<date.today().isoformat(): return self.send_json({'error':'New slot is unavailable or in the past'},409)
                        if ns['id']==a['slot_id']: return self.send_json({'error':'Choose a different slot to reschedule'},400)
                        try:
                            oldday=c.execute('SELECT slot_date FROM doctor_slots WHERE id=?',(a['slot_id'],)).fetchone()['slot_date']
                            c.execute("UPDATE appointments SET status='cancelled',queue_position=NULL WHERE id=?",(aid,))
                            offer_next(c,a['doctor_id'],oldday,a['slot_id']); requeue_day(c,a['doctor_id'],oldday)
                            qpos=c.execute("SELECT COALESCE(MAX(queue_position),0)+1 FROM appointments WHERE doctor_id=? AND slot_id IN (SELECT id FROM doctor_slots WHERE slot_date=?) AND status='confirmed'",(ns['doctor_id'],ns['slot_date'])).fetchone()[0]
                            cur=c.execute("INSERT INTO appointments(patient_id,doctor_id,slot_id,reason,queue_position) VALUES(?,?,?,?,?)",(a['patient_id'],ns['doctor_id'],ns['id'],a['reason'],qpos))
                            c.execute('INSERT INTO notifications(user_id,message) VALUES(?,?)',(u['id'],f'Appointment rescheduled. New appointment #{cur.lastrowid}.'))
                            return self.send_json({'message':'Appointment rescheduled','appointment_id':cur.lastrowid})
                        except sqlite3.IntegrityError:
                            c.rollback()
                            return self.send_json({'error':'New slot was just booked by another patient; your original booking was kept'},409)
                    if method=='PUT':
                        if u['role'] not in ('admin','doctor') or (u['role']=='doctor' and a['doctor_user']!=u['id']): return self.send_json({'error':'Forbidden'},403)
                        status=data.get('status')
                        if status not in ('completed','no_show','cancelled','confirmed'): return self.send_json({'error':'Invalid status'},400)
                        c.execute("UPDATE appointments SET status=?,queue_position=CASE WHEN ?='confirmed' THEN queue_position ELSE NULL END WHERE id=?",(status,status,aid))
                        sd=c.execute('SELECT doctor_id,slot_date FROM appointments a JOIN doctor_slots s ON s.id=a.slot_id WHERE a.id=?',(aid,)).fetchone(); requeue_day(c,sd['doctor_id'],sd['slot_date'])
                        if status=='cancelled': offer_next(c,sd['doctor_id'],sd['slot_date'],a['slot_id'])
                        return self.send_json({'message':'Appointment updated; queue recalculated'})
                if path=='/api/waitlist' and method=='POST':
                    if u['role']!='patient': return self.send_json({'error':'Patients only'},403)
                    p=c.execute('SELECT id FROM patients WHERE user_id=?',(u['id'],)).fetchone(); did=int(data.get('doctor_id',0)); day=data.get('desired_date','')
                    if not c.execute('SELECT 1 FROM doctors WHERE id=?',(did,)).fetchone() or not day or day<date.today().isoformat(): return self.send_json({'error':'Choose a valid doctor and current/future date'},400)
                    if c.execute("SELECT 1 FROM waitlist WHERE patient_id=? AND doctor_id=? AND desired_date=? AND status IN ('waiting','offered')",(p['id'],did,day)).fetchone(): return self.send_json({'error':'You are already on this waitlist'},409)
                    cur=c.execute("INSERT INTO waitlist(patient_id,doctor_id,desired_date) VALUES(?,?,?)",(p['id'],did,day)); return self.send_json({'message':'Added to waitlist','id':cur.lastrowid},201)
                if path.startswith('/api/waitlist/') and method=='POST':
                    wid=int(path.rsplit('/',1)[1]); w=c.execute('SELECT * FROM waitlist WHERE id=?',(wid,)).fetchone()
                    if not w: return self.send_json({'error':'Offer not found'},404)
                    if u['role']!='admin':
                        p=c.execute('SELECT id FROM patients WHERE user_id=?',(u['id'],)).fetchone()
                        if not p or p['id']!=w['patient_id']: return self.send_json({'error':'Forbidden'},403)
                    action=data.get('action')
                    if action=='accept' and w['status']=='offered':
                        if w['offer_expires_at'] and w['offer_expires_at']<=datetime.now(timezone.utc).isoformat(timespec='seconds'):
                            c.execute("UPDATE waitlist SET status='expired' WHERE id=?",(wid,)); offer_next(c,w['doctor_id'],w['desired_date'],w['offered_slot_id']); return self.send_json({'error':'Offer expired; next patient has been notified'},409)
                        slot=c.execute('SELECT * FROM doctor_slots WHERE id=?',(w['offered_slot_id'],)).fetchone()
                        try:
                            cur=c.execute("INSERT INTO appointments(patient_id,doctor_id,slot_id,reason,queue_position) VALUES(?,?,?,'Waitlist offer',1)",(w['patient_id'],w['doctor_id'],w['offered_slot_id']))
                            c.execute("UPDATE waitlist SET status='accepted' WHERE id=?",(wid,)); return self.send_json({'message':'Offer accepted; appointment confirmed','appointment_id':cur.lastrowid})
                        except sqlite3.IntegrityError: return self.send_json({'error':'This slot has already been claimed'},409)
                    if action=='decline' and w['status']=='offered':
                        c.execute("UPDATE waitlist SET status='declined' WHERE id=?",(wid,)); offer_next(c,w['doctor_id'],w['desired_date'],w['offered_slot_id'])
                        return self.send_json({'message':'Offer declined; next eligible patient notified'})
                    return self.send_json({'error':'Invalid waitlist action'},400)
                if (path=='/api/doctor/slots' or path.startswith('/api/doctor/slots/')) and method in ('POST','PUT','DELETE'):
                    if u['role']!='doctor': return self.send_json({'error':'Doctors only'},403)
                    did=c.execute('SELECT id FROM doctors WHERE user_id=?',(u['id'],)).fetchone()['id']
                    if method in ('POST','PUT'):
                        start=data.get('start_time',''); end=data.get('end_time',''); day=data.get('slot_date','')
                        if not day or not start or not end or end<=start or day<date.today().isoformat(): return self.send_json({'error':'Enter a valid future date and time range'},400)
                        sid=int(path.rsplit('/',1)[1]) if path.count('/')>3 else None
                        overlap=c.execute("SELECT 1 FROM doctor_slots WHERE doctor_id=? AND slot_date=? AND start_time<? AND end_time>? AND id!=COALESCE(?,0)",(did,day,end,start,sid or 0)).fetchone()
                        if overlap: return self.send_json({'error':'This schedule overlaps an existing slot'},409)
                        if method=='POST':
                            cur=c.execute('INSERT INTO doctor_slots(doctor_id,slot_date,start_time,end_time) VALUES(?,?,?,?)',(did,day,start,end)); return self.send_json({'id':cur.lastrowid,'message':'Availability added'},201)
                        cur=c.execute('UPDATE doctor_slots SET slot_date=?,start_time=?,end_time=? WHERE id=? AND doctor_id=? AND NOT EXISTS(SELECT 1 FROM appointments WHERE slot_id=?)',(day,start,end,sid,did,sid))
                        if not cur.rowcount: return self.send_json({'error':'Slot not found or has appointment history'},409)
                        return self.send_json({'message':'Availability updated'})
                    sid=int(path.rsplit('/',1)[1]) if path.count('/')>3 else int(data.get('slot_id',0))
                    try:
                        cur=c.execute('DELETE FROM doctor_slots WHERE id=? AND doctor_id=? AND NOT EXISTS(SELECT 1 FROM appointments WHERE slot_id=?)',(sid,did,sid))
                        if not cur.rowcount: return self.send_json({'error':'Slot not found or has appointment history'},409)
                        return self.send_json({'message':'Availability removed'})
                    except sqlite3.IntegrityError: return self.send_json({'error':'Slot has appointment history'},409)
                # Admin CRUD: users, departments, doctors and slots.
                if path.startswith('/api/admin/'):
                    if u['role']!='admin': return self.send_json({'error':'Admin access required'},403)
                    bits=path.strip('/').split('/'); resource=bits[2] if len(bits)>2 else ''; rid=int(bits[3]) if len(bits)>3 else None
                    if resource=='doctors':
                        if method=='POST':
                            if len(data.get('password',''))<14: return self.send_json({'error':'Password must contain at least 14 characters'},400)
                            cur=c.execute('INSERT INTO users(name,email,password_hash,role,phone) VALUES(?,?,?,?,?)',(data['name'],data['email'].lower(),pw_hash(data['password']),'doctor',data.get('phone','')))
                            did=c.execute('INSERT INTO doctors(user_id,department_id,specialization,experience,consultation_fee,bio) VALUES(?,?,?,?,?,?)',(cur.lastrowid,int(data['department_id']),data.get('specialization','General'),int(data.get('experience',0)),float(data.get('consultation_fee',0)),data.get('bio',''))).lastrowid
                            return self.send_json({'id':did,'message':'Doctor created'},201)
                        if method=='PUT' and rid:
                            d=c.execute('SELECT user_id FROM doctors WHERE id=?',(rid,)).fetchone()
                            if not d: return self.send_json({'error':'Doctor not found'},404)
                            c.execute('UPDATE users SET name=?,email=?,phone=? WHERE id=?',(data['name'],data['email'].lower(),data.get('phone',''),d['user_id']))
                            c.execute('UPDATE doctors SET department_id=?,specialization=?,experience=?,consultation_fee=?,bio=? WHERE id=?',(int(data['department_id']),data['specialization'],int(data.get('experience',0)),float(data.get('consultation_fee',0)),data.get('bio',''),rid))
                            return self.send_json({'message':'Doctor updated'})
                        if method=='DELETE' and rid:
                            d=c.execute('SELECT user_id FROM doctors WHERE id=?',(rid,)).fetchone()
                            if not d: return self.send_json({'error':'Doctor not found'},404)
                            c.execute('UPDATE users SET active=0 WHERE id=?',(d['user_id'],)); return self.send_json({'message':'Doctor deactivated; history preserved'})
                    if resource=='departments':
                        if method=='POST':
                            cur=c.execute('INSERT INTO departments(name,description) VALUES(?,?)',(data['name'],data.get('description',''))); return self.send_json({'id':cur.lastrowid},201)
                        if method=='PUT' and rid: c.execute('UPDATE departments SET name=?,description=? WHERE id=?',(data['name'],data.get('description',''),rid)); return self.send_json({'message':'Department updated'})
                        if method=='DELETE' and rid:
                            try: c.execute('DELETE FROM departments WHERE id=?',(rid,)); return self.send_json({'message':'Department deleted'})
                            except sqlite3.IntegrityError: return self.send_json({'error':'Department is in use; reassign doctors first'},409)
                    if resource=='users':
                        if method=='POST':
                            role=data.get('role','patient')
                            if role not in ('patient','doctor','admin'): return self.send_json({'error':'Invalid role'},400)
                            if len(data.get('password',''))<14: return self.send_json({'error':'Password must contain at least 14 characters'},400)
                            cur=c.execute('INSERT INTO users(name,email,password_hash,role,phone) VALUES(?,?,?,?,?)',(data['name'],data['email'].lower(),pw_hash(data['password']),role,data.get('phone','')))
                            if role=='patient': c.execute('INSERT INTO patients(user_id) VALUES(?)',(cur.lastrowid,))
                            if role=='doctor': c.execute('INSERT INTO doctors(user_id,department_id,specialization,experience,consultation_fee) VALUES(?,?,?,?,?)',(cur.lastrowid,int(data['department_id']),data.get('specialization','General'),int(data.get('experience',0)),float(data.get('consultation_fee',0))))
                            return self.send_json({'id':cur.lastrowid,'message':'User created'},201)
                        if method=='PUT' and rid:
                            c.execute('UPDATE users SET name=?,email=?,phone=?,active=? WHERE id=?',(data['name'],data['email'].lower(),data.get('phone',''),int(data.get('active',1)),rid)); return self.send_json({'message':'User updated'})
                        if method=='DELETE' and rid:
                            if rid==u['id']: return self.send_json({'error':'You cannot delete your own admin account'},400)
                            c.execute('UPDATE users SET active=0 WHERE id=?',(rid,)); return self.send_json({'message':'User deactivated (history preserved)'})
                    if resource=='appointments':
                        if method=='POST':
                            slot=c.execute('SELECT * FROM doctor_slots WHERE id=? AND is_available=1',(int(data.get('slot_id',0)),)).fetchone()
                            if not slot or slot['slot_date']<date.today().isoformat(): return self.send_json({'error':'Slot unavailable or in the past'},409)
                            patient=c.execute('SELECT id FROM patients WHERE id=?',(int(data.get('patient_id',0)),)).fetchone()
                            if not patient: return self.send_json({'error':'Patient not found'},404)
                            qpos=c.execute("SELECT COALESCE(MAX(queue_position),0)+1 FROM appointments WHERE doctor_id=? AND slot_id IN (SELECT id FROM doctor_slots WHERE slot_date=?) AND status='confirmed'",(slot['doctor_id'],slot['slot_date'])).fetchone()[0]
                            cur=c.execute('INSERT INTO appointments(patient_id,doctor_id,slot_id,reason,queue_position) VALUES(?,?,?,?,?)',(patient['id'],slot['doctor_id'],slot['id'],data.get('reason','Admin booking'),qpos))
                            pu=c.execute('SELECT user_id FROM patients WHERE id=?',(patient['id'],)).fetchone()['user_id']
                            c.execute('INSERT INTO notifications(user_id,message) VALUES(?,?)',(pu,f'An appointment was booked for you on {slot["slot_date"]} at {slot["start_time"]}.'))
                            return self.send_json({'id':cur.lastrowid,'message':'Appointment created'},201)
                        if rid and method=='PUT':
                            status=data.get('status')
                            if status not in ('confirmed','completed','cancelled','no_show'): return self.send_json({'error':'Invalid status'},400)
                            old=c.execute('SELECT doctor_id,slot_id FROM appointments WHERE id=?',(rid,)).fetchone()
                            if not old: return self.send_json({'error':'Appointment not found'},404)
                            day=c.execute('SELECT slot_date FROM doctor_slots WHERE id=?',(old['slot_id'],)).fetchone()['slot_date']
                            c.execute("UPDATE appointments SET status=?,queue_position=CASE WHEN ?='confirmed' THEN queue_position ELSE NULL END WHERE id=?",(status,status,rid))
                            requeue_day(c,old['doctor_id'],day)
                            if status=='cancelled': offer_next(c,old['doctor_id'],day,old['slot_id'])
                            return self.send_json({'message':'Appointment updated; queue recalculated'})
                        if rid and method=='DELETE':
                            old=c.execute('SELECT doctor_id,slot_id FROM appointments WHERE id=?',(rid,)).fetchone()
                            if not old: return self.send_json({'error':'Appointment not found'},404)
                            day=c.execute('SELECT slot_date FROM doctor_slots WHERE id=?',(old['slot_id'],)).fetchone()['slot_date']
                            c.execute("UPDATE appointments SET status='cancelled',queue_position=NULL WHERE id=?",(rid,))
                            offer_next(c,old['doctor_id'],day,old['slot_id']); requeue_day(c,old['doctor_id'],day)
                            return self.send_json({'message':'Appointment cancelled and slot recovery checked'})
                    if resource=='notifications':
                        if method=='POST':
                            message=data.get('message','').strip(); target=int(data.get('user_id',0) or 0)
                            if not message: return self.send_json({'error':'Notification message is required'},400)
                            if target==0:
                                ids=[r['id'] for r in c.execute('SELECT id FROM users WHERE active=1')]
                            else:
                                ids=[target] if c.execute('SELECT 1 FROM users WHERE id=? AND active=1',(target,)).fetchone() else []
                            if not ids: return self.send_json({'error':'Target user not found'},404)
                            c.executemany('INSERT INTO notifications(user_id,message) VALUES(?,?)',[(uid,message) for uid in ids])
                            return self.send_json({'message':f'Notification sent to {len(ids)} user(s)'},201)
                        if rid and method=='DELETE':
                            cur=c.execute('DELETE FROM notifications WHERE id=?',(rid,))
                            if not cur.rowcount: return self.send_json({'error':'Notification not found'},404)
                            return self.send_json({'message':'Notification deleted'})
                    if resource=='waitlist' and rid and method=='DELETE':
                        cur=c.execute('DELETE FROM waitlist WHERE id=?',(rid,))
                        if not cur.rowcount: return self.send_json({'error':'Waitlist record not found'},404)
                        return self.send_json({'message':'Waitlist record removed'})
                    if resource=='slots':
                        if method in ('POST','PUT'):
                            did=int(data['doctor_id']); day=data['slot_date']; start=data['start_time']; end=data['end_time']
                            if day<date.today().isoformat() or end<=start: return self.send_json({'error':'Enter a valid current/future date and time range'},400)
                            overlap=c.execute("SELECT 1 FROM doctor_slots WHERE doctor_id=? AND slot_date=? AND start_time<? AND end_time>? AND id!=COALESCE(?,0)",(did,day,end,start,rid or 0)).fetchone()
                            if overlap: return self.send_json({'error':'This schedule overlaps an existing slot'},409)
                            if method=='POST':
                                cur=c.execute('INSERT INTO doctor_slots(doctor_id,slot_date,start_time,end_time) VALUES(?,?,?,?)',(did,day,start,end)); return self.send_json({'id':cur.lastrowid},201)
                            cur=c.execute('UPDATE doctor_slots SET doctor_id=?,slot_date=?,start_time=?,end_time=? WHERE id=? AND NOT EXISTS(SELECT 1 FROM appointments WHERE slot_id=?)',(did,day,start,end,rid,rid))
                            if not cur.rowcount: return self.send_json({'error':'Slot not found or has appointment history'},409)
                            return self.send_json({'message':'Slot updated'})
                        if method=='DELETE' and rid:
                            try: c.execute('DELETE FROM doctor_slots WHERE id=?',(rid,)); return self.send_json({'message':'Slot deleted'})
                            except sqlite3.IntegrityError: return self.send_json({'error':'Slot has appointment history'},409)
                if path=='/api/profile' and method=='PUT':
                    c.execute('UPDATE users SET name=?,phone=? WHERE id=?',(data.get('name',u['name']),data.get('phone',''),u['id'])); u['name']=data.get('name',u['name']); return self.send_json({'message':'Profile updated'})
                return self.send_json({'error':'Route not found'},404)
        except sqlite3.IntegrityError as e: return self.send_json({'error':'Database constraint: '+str(e)},409)
        except Exception as e: return self.send_json({'error':str(e)},400)

def waitlist_expiry_worker():
    while True:
        time.sleep(15)
        try:
            with LOCK, connect() as c: expire_offers(c)
        except Exception as exc:
            print('Waitlist expiry worker:',exc)

if __name__=='__main__':
    init_db(); migrate_db(); seed(); threading.Thread(target=waitlist_expiry_worker,daemon=True).start()
    print(f'MediFlow running at http://{HOST}:{PORT}')
    ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
