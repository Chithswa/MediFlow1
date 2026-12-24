"""HTTP integration tests: auth, role permissions and booking workflow."""
import json, os, tempfile, threading, unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener
from http.cookiejar import CookieJar
from http.server import ThreadingHTTPServer
import app

class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_db=app.DB
        f=tempfile.NamedTemporaryFile(delete=False); f.close(); cls.db_path=f.name; app.DB=Path(f.name)
        app.SESSIONS.clear(); app.init_db(); app.migrate_db(); app.seed()
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        cls.base=f'http://127.0.0.1:{cls.server.server_address[1]}'
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True); cls.thread.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(timeout=2)
        app.SESSIONS.clear(); app.DB=cls.old_db
        try: os.unlink(cls.db_path)
        except OSError: pass
    def setUp(self):
        self.client=build_opener(__import__('urllib.request').request.HTTPCookieProcessor(CookieJar()))
    def request(self,method,path,data=None,csrf=None,expected=200):
        headers={'Content-Type':'application/json'}
        if csrf: headers['X-CSRF-Token']=csrf
        req=Request(self.base+path,data=json.dumps(data).encode() if data is not None else None,headers=headers,method=method)
        try:
            with self.client.open(req,timeout=3) as r: result=json.loads(r.read()); code=r.status
        except HTTPError as e: result=json.loads(e.read()); code=e.code
        self.assertEqual(code,expected,result)
        return result
    def login(self,email,password):
        result=self.request('POST','/api/login',{'email':email,'password':password})
        return self.request('GET','/api/me')['csrf']
    def test_pwa_manifest_is_served(self):
        req=Request(self.base+'/manifest.webmanifest')
        with self.client.open(req,timeout=3) as response:
            manifest=json.loads(response.read())
            self.assertEqual(response.status,200)
            self.assertEqual(manifest['display'],'standalone')
            self.assertTrue(any(icon['sizes']=='192x192' for icon in manifest['icons']))

    def test_service_worker_is_served(self):
        req=Request(self.base+'/sw.js')
        with self.client.open(req,timeout=3) as response:
            body=response.read().decode()
            self.assertEqual(response.status,200)
            self.assertIn("url.pathname.startsWith('/api/')",body)
            self.assertIn("/offline.html",body)

    def test_role_authorization_blocks_patient_from_admin(self):
        self.login('patient1@mediflow.test','Patient@123')
        self.request('GET','/api/admin/summary',expected=403)
    def test_doctor_schedule_is_private_to_doctor_role(self):
        self.login('patient1@mediflow.test','Patient@123')
        self.request('GET','/api/doctor/slots',expected=403)
    def test_patient_can_book_and_cancel_slot(self):
        csrf=self.login('patient20@mediflow.test','Patient@123')
        slots=self.request('GET','/api/slots?doctor_id=10&date='+__import__('datetime').date.today().isoformat())
        free=next(x for x in slots if x['available'])
        created=self.request('POST','/api/appointments',{'slot_id':free['id'],'reason':'Integration test'},csrf,201)
        self.assertGreater(created['id'],0)
        self.request('POST','/api/appointments',{'slot_id':free['id']},csrf,409)
        self.request('DELETE',f"/api/appointments/{created['id']}",{},csrf,200)
        rebooked=self.request('POST','/api/appointments',{'slot_id':free['id']},csrf,201)
        self.assertGreater(rebooked['id'],created['id'])
    def test_patient_can_reschedule_confirmed_booking(self):
        csrf=self.login('patient20@mediflow.test','Patient@123')
        day=__import__('datetime').date.today().isoformat()
        slots=self.request('GET','/api/slots?doctor_id=9&date='+day)
        free=[x for x in slots if x['available']]
        self.assertGreaterEqual(len(free),2)
        booked=self.request('POST','/api/appointments',{'slot_id':free[0]['id']},csrf,201)
        moved=self.request('PUT',f"/api/appointments/{booked['id']}",{'action':'reschedule','slot_id':free[1]['id']},csrf,200)
        self.assertGreater(moved['appointment_id'],0)

    def test_doctor_can_manage_own_schedule(self):
        csrf=self.login('doctor10@mediflow.test','Doctor@123')
        from datetime import date, timedelta
        day=(date.today()+timedelta(days=15)).isoformat()
        created=self.request('POST','/api/doctor/slots',{'slot_date':day,'start_time':'18:00','end_time':'18:30'},csrf,201)
        self.request('PUT',f"/api/doctor/slots/{created['id']}",{'slot_date':day,'start_time':'18:30','end_time':'19:00'},csrf,200)
        self.request('DELETE','/api/doctor/slots',{'slot_id':created['id']},csrf,200)

    def test_admin_can_create_appointment_for_patient(self):
        csrf=self.login('admin@mediflow.test','Admin@123')
        users=self.request('GET','/api/admin/users')
        patient=next(x for x in users if x['role']=='patient' and x['active'])
        day=__import__('datetime').date.today().isoformat()
        slots=self.request('GET','/api/slots?doctor_id=8&date='+day)
        free=next(x for x in slots if x['available'])
        created=self.request('POST','/api/admin/appointments',{'patient_id':patient['patient_id'],'slot_id':free['id']},csrf,201)
        self.assertGreater(created['id'],0)

    def test_failed_reschedule_keeps_original_booking(self):
        csrf=self.login('patient20@mediflow.test','Patient@123')
        day=__import__('datetime').date.today().isoformat()
        slots=self.request('GET','/api/slots?doctor_id=10&date='+day)
        free=next(x for x in slots if x['available'])
        created=self.request('POST','/api/appointments',{'slot_id':free['id']},csrf,201)
        with app.connect() as c:
            occupied=c.execute("SELECT slot_id FROM appointments WHERE status='confirmed' LIMIT 1").fetchone()['slot_id']
        self.request('PUT',f"/api/appointments/{created['id']}",{'action':'reschedule','slot_id':occupied},csrf,409)
        own=self.request('GET','/api/appointments')
        original=next(x for x in own if x['id']==created['id'])
        self.assertEqual(original['status'],'confirmed')

    def test_admin_can_view_staff_only_ml_endpoint(self):
        self.login('admin@mediflow.test','Admin@123')
        result=self.request('GET','/api/admin/predictions')
        self.assertIn('available',result)

    def test_admin_can_broadcast_notification(self):
        csrf=self.login('admin@mediflow.test','Admin@123')
        result=self.request('POST','/api/admin/notifications',{'user_id':0,'message':'Scheduled system maintenance demo'},csrf,201)
        self.assertIn('user(s)',result['message'])

    def test_admin_can_create_department(self):
        csrf=self.login('admin@mediflow.test','Admin@123')
        result=self.request('POST','/api/admin/departments',{'name':'Integration Testing','description':'Test department'},csrf,201)
        self.assertGreater(result['id'],0)

if __name__=='__main__': unittest.main()
