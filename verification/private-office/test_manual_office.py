import http.client
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode
import ui_authenticated as ui
import server as legacy
import manual_portfolio as store

class ManualOfficeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"manual.sqlite"
        self.host="fixture.up.railway.app"
        self.origin="https://"+self.host
        self.token="fixture-only-"+("a"*48)
        self.server=ui.Server(("127.0.0.1",0),legacy.Auth(self.token,self.origin),self.db)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.cookie=None
    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)
    def request(self,method,path,data=None,origin=None):
        headers={"Host":self.host}
        if self.cookie:headers["Cookie"]=self.cookie
        if data is not None:
            headers.update({"Origin":origin or self.origin,"Content-Type":"application/x-www-form-urlencoded"})
        c=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
        try:
            c.request(method,path,urlencode(data) if data is not None else None,headers)
            res=c.getresponse()
            return res.status,dict(res.getheaders()),res.read().decode()
        finally:c.close()
    def login(self):
        status,h,_=self.request("POST","/login",{"token":self.token})
        self.assertEqual(status,303)
        self.cookie=h["Set-Cookie"].split(";")[0]
    def form(self,revision="",positions="TEST,USD,2,9,10"):
        return {"revision":revision,"as_of":"2026-01-01T00:00:00+00:00",
                "krw":"1000","usd":"0","fx":"1400","positions":positions}
    def test_requires_auth_and_same_origin(self):
        self.assertEqual(self.request("GET","/assets/manual")[0],303)
        self.assertEqual(self.request("POST","/assets/manual",self.form())[0],303)
        self.login()
        self.assertEqual(self.request("POST","/assets/manual",self.form(),"https://other.example")[0],403)
        self.assertFalse(self.db.exists())
    def test_persist_reload_conflict_and_delete(self):
        self.login()
        self.assertEqual(self.request("GET","/assets/manual")[0],200)
        self.assertEqual(self.request("POST","/assets/manual",self.form())[0],303)
        rev,s=store.latest_record(self.db)
        self.assertEqual(s["nav_krw"],"29000")
        st,h,b=self.request("GET","/assets/manual")
        self.assertEqual(st,200)
        self.assertIn("29000",b)
        self.assertIn("no-store",h["Cache-Control"])
        self.assertEqual(self.request("POST","/assets/manual",self.form())[0],409)
        self.assertEqual(self.request("POST","/assets/manual",self.form(rev,""))[0],303)
        self.assertEqual(store.latest(self.db)["positions"],[])
        self.assertEqual(self.request("GET","/api/portfolio")[0],503)
    def test_disabled_and_escaping(self):
        self.login()
        self.server.manual_db=None
        self.assertEqual(self.request("POST","/assets/manual",self.form())[0],503)
        self.server.manual_db=self.db
        self.assertEqual(self.request("POST","/assets/manual",self.form(positions="<script>,USD,2,9,10"))[0],303)
        body=self.request("GET","/assets/manual")[2]
        self.assertNotIn("<script>",body)
        self.assertIn("&lt;script&gt;",body)
    def test_backup_and_restore_no_overwrite(self):
        self.login()
        self.assertEqual(self.request("POST","/assets/manual",self.form())[0],303)
        b=Path(self.tmp.name)/"backup.sqlite"
        restored=Path(self.tmp.name)/"restored.sqlite"
        store.backup(self.db,b)
        store.backup(b,restored)
        self.assertEqual(store.latest_record(self.db),store.latest_record(restored))
        with self.assertRaises(ValueError):store.backup(self.db,b)

    def test_journal_http_and_revision(self):
        import manual_journal as j
        path="/assets/manual/transactions"
        form={"id":"test-deposit","prior":"","kind":"DEPOSIT","at":"2026-01-02T00:00:00+00:00","currency":"KRW","symbol":"","quantity":"","price":"","fee":"","amount":"1000","note":""}
        self.assertEqual(self.request("POST",path,form)[0],303)
        self.assertFalse(self.db.exists())
        self.login()
        self.assertEqual(self.request("GET",path)[0],200)
        self.assertFalse(self.db.exists())
        self.assertEqual(self.request("POST",path,form,"https://evil.example")[0],403)
        self.assertEqual(self.request("POST",path,form)[0],303)
        self.assertIn("1000",self.request("GET",path)[2])
        active=j.read(self.db)["records"][0]
        form["amount"]="2000"
        self.assertEqual(self.request("POST",path,form)[0],409)
        form["prior"]=active["digest"]
        self.assertEqual(self.request("POST",path,form)[0],303)
        self.assertEqual(j.read(self.db)["totals"]["KRW"]["external_flow"],"2000")

    def test_accounting_and_home_no_synthetic_nav(self):
        self.assertEqual(self.request("GET","/assets/manual/performance")[0],303)
        self.login()
        st,h,b=self.request("GET","/workspace?space=office")
        self.assertEqual(st,200)
        self.assertIn("수동 스냅샷 미입력",b)
        self.assertNotIn("합성 성과 엔진",b)
        self.assertEqual(self.request("POST","/assets/manual",self.form())[0],303)
        self.assertIn("29000",self.request("GET","/workspace?space=office")[2])
        st,h,b=self.request("GET","/assets/manual/performance")
        self.assertEqual(st,200)
        self.assertIn("OPENING_AND_CLOSING_SNAPSHOTS_REQUIRED",b)
        self.assertIn("no-store",h["Cache-Control"])

    def test_locked_storage_blocks_every_private_route_but_public_ui(self):
        class Gate:
            def check(self,db):return {"private_access":False}
        self.server.require_encrypted=True;self.server.private_gate=Gate()
        self.login()
        self.assertEqual(self.request("GET","/workspace?space=field")[0],200)
        self.assertIn("개인 암호화 저장소 잠김",self.request("GET","/workspace?space=office")[2])
        for path in ("/assets/manual","/assets/manual/transactions","/assets/manual/performance"):
            self.assertEqual(self.request("GET",path)[0],503)
        self.assertEqual(self.request("POST","/assets/manual",self.form())[0],503)
        self.assertFalse(self.db.exists())
