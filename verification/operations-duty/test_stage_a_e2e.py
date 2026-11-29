"""One isolated end-to-end fixture: persisted collector -> sender -> actual UI HTTP.
Separate subprocess avoids pinned collector module name collisions. No live network.
"""
import unittest,tempfile,os,sys,subprocess,json,time,http.client
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from urllib.parse import urlencode
import stage_a_cycle as c
import public_duty as pub
import stage_a_send as send
import archive_dispatch as a
ROOT=Path(__file__).resolve().parents[2]
CHILD=r'''
import sys,os
from pathlib import Path
from scripts.qt_release_offline import restrict_network
restrict_network()
sys.path.insert(0,str(Path(sys.argv[1])/"verification/private-office"))
sys.path.insert(0,str(Path(sys.argv[1])/"verification/operations-duty"))
sys.path.insert(0,str(Path(sys.argv[1])/"research/market_data_vault"))
sys.path.insert(0,str(Path(sys.argv[1])/"research/qt_mri"))
import ui_authenticated as u,stage_a_transport as t,server
s=u.Server(("127.0.0.1",0),server.Auth("a"*48,"https://fixture.up.railway.app"),stage_receiver=t.Receiver(Path(sys.argv[2]),b"a"*32,b"b"*32,"SCENARIO"))
print(s.server_port,flush=True);s.serve_forever()
'''
class E2E(unittest.TestCase):
    def test_existing_cycle_sender_receiver_and_three_spaces(self):
        with tempfile.TemporaryDirectory(prefix="qt-stage-a-") as tmp:
            root=Path(tmp);dest=root/"receiver";dest.mkdir(mode=0o700)
            b,t=a.modules()
            from test_bls_direct import fixture
            # Fixed clock with explicit raw provider fixtures. Receipt clock is real.
            from test_public_duty import at
            n=at(19,10);fixed=datetime.fromtimestamp(n,timezone.utc)
            raw=json.dumps(fixture()).encode()
            xml=b"<feed><entry><properties><NEW_DATE>2026-11-27</NEW_DATE><BC_2YEAR>4.69</BC_2YEAR><BC_10YEAR>4.94</BC_10YEAR></properties></entry></feed>"
            original=a.persist
            def collect(sop,now):
                with patch.object(pub.bls,"fetch",return_value=raw),patch.object(pub.treasury,"fetch",return_value=(xml,t.vault.official_url(2026))):
                    return pub.collect(sop,now)
            with patch.object(a,"persist",side_effect=lambda config,sop,raw,url:original(config,sop,raw,url,fixed)):
                c.cycle(root,n,"SCENARIO",loader=collect)
            # Carry collected historical data to a current fixture projection clock,
            # not a changed observation date. No production freshness assertion.
            view=c.projection.contract.read(root/"duty.json",os.getuid(),n)
            body={k:view[k] for k in ("schema","environment","generated_at","jobs","periods","hq_unknown","trade_authorized")}
            now=int(time.time());body["generated_at"]=now
            c.projection.write(root/"duty.json",body,now)
            env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"PYTHONPATH":str(ROOT),"PYTHONDONTWRITEBYTECODE":"1","HOME":tmp}
            proc=subprocess.Popen([sys.executable,"-B","-c",CHILD,str(ROOT),str(dest/"stage-a-receipts.sqlite")],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,env=env)
            try:
                import select
                self.assertTrue(select.select([proc.stdout],[],[],15)[0],"Office startup timeout")
                line=proc.stdout.readline();self.assertTrue(line.strip().isdigit(),"Office startup failed")
                port=int(line)
                def http(path,method="GET",data=None,headers=None):
                    con=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
                    try:
                        con.request(method,path,data,{"Host":"fixture.up.railway.app",**(headers or {})});r=con.getresponse();return r.status,dict(r.getheaders()),r.read()
                    finally:con.close()
                def exchange(url,obj,key):
                    status,_,raw=http(send.t.PATH,"POST",send.t.p.canonical(obj),{"Content-Type":"application/json"});self.assertEqual(status,200)
                    return send.t.verify_receipt(obj,json.loads(raw),key)
                with patch.object(send.t,"exchange",side_effect=exchange):
                    v=send.send(root/"duty.json",os.getuid(),"https://fixture.up.railway.app"+send.t.PATH,b"a"*32,b"b"*32,root/"intent")
                    self.assertEqual(v["state"],"DURABLY_RECEIVED")
                    self.assertTrue((root/"intent.verified").exists())
                    with self.assertRaises(FileExistsError):send.send(root/"duty.json",os.getuid(),"https://fixture.up.railway.app"+send.t.PATH,b"a"*32,b"b"*32,root/"intent")
                health=send.t.health_request(int(time.time()),"a"*32,b"a"*32)
                status,_,data=http(send.t.HEALTH_PATH,"POST",send.t.p.canonical(health),{"Content-Type":"application/json"})
                self.assertEqual(status,200);self.assertEqual(send.t.verify_health(health,json.loads(data),b"b"*32)["state"],"RECENT_PROJECTION")
                self.assertEqual(http("/workspace?space=field")[0],303)
                status,headers,_=http("/login","POST",urlencode({"token":"a"*48}),{"Origin":"https://fixture.up.railway.app","Content-Type":"application/x-www-form-urlencoded"})
                self.assertEqual(status,303);cookie={"Cookie":headers["Set-Cookie"].split(";")[0]}
                for space in ("field","lab","office"):self.assertEqual(http("/workspace?space="+space,headers=cookie)[0],200)
                self.assertIn(b"4.69",http("/workspace?space=field",headers=cookie)[2])
                self.assertEqual(http("/assets/manual",headers=cookie)[0],503)
            finally:
                proc.terminate()
                try:proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:proc.kill();proc.communicate()
