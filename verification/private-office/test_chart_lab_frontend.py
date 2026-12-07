import json,unittest
from pathlib import Path
from test_ui_authenticated import AuthUI
import chart_lab_frontend as f
class Fixture:
    assets=f.ASSETS if (f.ASSETS/'index.html').exists() else Path(__file__).resolve().parents[1]/'chart-lab-native'
    ready=lambda self:True
    def document(self):return f.document(self.assets)
    def execute(self,op,body):
        if op=="route":return {"route":"SKILL"}
        raise f.RemoteUnavailable("fixture")
    class engine:
        canon=staticmethod(lambda x:f.canonical(x).decode())
class FrontendTests(unittest.TestCase):
    def setUp(self):
        self.office=AuthUI();self.office.setUp();self.addCleanup(self.office.tearDown)
    def test_auth_routes_and_existing_board(self):
        self.assertEqual(self.office.request("/chart-lab")[0],303)
        self.office.login()
        self.assertEqual(self.office.request("/chart-lab")[0],503)
        self.office.server.chart_lab=Fixture()
        status,h,b=self.office.request("/chart-lab")
        self.assertEqual(status,200);self.assertIn("script-src 'self'",h["Content-Security-Policy"])
        self.assertNotIn("__TOKEN__",b);self.assertIn("/chart-lab/workspace.js",b);self.assertIn('id="rail"',b);self.assertIn('id="close"',b)
        self.assertIn("/chart-lab",self.office.request("/workspace?space=lab")[2])
        self.assertIn("연구본부",self.office.request("/workspace?space=office")[2])
        self.assertIn("투자 업무 대장",self.office.request("/legacy")[2])
        self.assertNotIn("X-Local-Token",self.office.request("/chart-lab/workspace.js")[2])
        def post(op,origin):
            return self.office.request("/chart-lab/"+op,"POST",'{"text":"test"}',{"Origin":origin,"Content-Type":"application/json"})
        self.assertEqual(post("route","https://wrong.invalid")[0],403)
        self.assertEqual(json.loads(post("route",self.office.origin)[2]),{"route":"SKILL"})
        self.assertEqual(post("new",self.office.origin)[0],503)
        self.office.cookie=None
        self.assertEqual(post("route",self.office.origin)[0],401)
    def test_signed_binding(self):
        q=f.envelope("route",{"text":"test"},100,b"R"*32)
        r=f.signed({"schema":f.SCHEMA,"nonce":q["nonce"],"request_sha":f.digest(q),"checked_at":100,"body":{"route":"SKILL"},"trade_authorized":False,"external_ai_authorized":False},b"S"*32)
        self.assertEqual(f.verify_reply(q,r,b"S"*32,100),{"route":"SKILL"})
        with self.assertRaises(ValueError):f.verify_reply(q,{**r,"trade_authorized":True},b"S"*32,100)
        with self.assertRaises(ValueError):f.verify_reply(q,r,b"S"*32,160)
