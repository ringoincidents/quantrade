"""Existing Office Auth + Chart Lab gateway over real loopback HTTP."""
import json,tempfile,unittest
from pathlib import Path
from test_ui_authenticated import AuthUI
from chart_lab_office import Lab
class FixtureGate:
    def __init__(self):self.open=True
    def check(self,path):return {"private_access":self.open}
class ChartOfficeTests(unittest.TestCase):
    def setUp(self):
        self.office=AuthUI()
        self.office.setUp()
        self.addCleanup(self.office.tearDown)
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/"chart-lab-v03.sqlite"
        self.db.touch(mode=0o600)
        self.gate=FixtureGate()
    def post(self,op,body,origin=None):
        return self.office.request("/chart-lab/"+op,"POST",json.dumps(body),{"Origin":origin or self.office.origin,"Content-Type":"application/json"})
    def test_default_disabled_and_auth(self):
        self.assertEqual(self.office.request("/chart-lab")[0],401)
        self.office.login()
        self.assertEqual(self.office.request("/chart-lab")[0],503)
        self.office.server.chart_lab=Lab(self.db,self.gate)
        status,h,b=self.office.request("/chart-lab")
        self.assertEqual(status,200)
        self.assertIn("script-src 'self'",h["Content-Security-Policy"])
        self.assertNotIn("__TOKEN__",b)
        self.assertIn('/chart-lab/workspace.js',b)
        self.assertEqual(self.office.request("/chart-lab/workspace.js")[0],200)
        self.assertEqual(self.post("new",{},origin="https://evil.invalid")[0],403)
        self.office.cookie=None
        self.assertEqual(self.post("new",{})[0],401)
    def test_session_and_gate(self):
        self.office.login()
        self.office.server.chart_lab=Lab(self.db,self.gate)
        status,_,body=self.post("new",{})
        self.assertEqual(status,200)
        d=json.loads(body)
        self.assertFalse(d["order_authorized"])
        self.assertFalse(d["external_ai_authorized"])
        self.assertEqual(len(d["snapshot"]["bars"]),1200)
        cmd={"op":"select","args":{"range":[80,100]},"rev":0,"snapshot":d["snapshot"]["id"]}
        status,_,body=self.post("command",{"session":d["session"],"command":cmd})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)["state"]["revision"],1)
        self.assertEqual(self.post("command",{"session":d["session"],"command":cmd})[0],400)
        self.office.server.chart_lab=Lab(self.db,self.gate)
        self.assertEqual(json.loads(self.post("read",{"session":d["session"]})[2])["state"]["revision"],1)
        self.gate.open=False
        self.assertEqual(self.post("read",{"session":d["session"]})[0],503)
    def test_stage_a_denied(self):
        self.office.login()
        self.office.server.chart_lab=Lab(self.db,self.gate)
        self.office.server.stage_source=object()
        self.assertEqual(self.office.request("/chart-lab")[0],503)
        self.assertEqual(self.post("new",{})[0],503)
