import json,ssl,subprocess,tempfile,threading,time,unittest
from pathlib import Path
from chart_lab_office import Lab
from chart_lab_remote import Endpoint,RemoteLab,envelope,verify_reply,client_context,make_server,PATH,RemoteUnavailable
class Gate:
    open=True
    def check(self,path):return {"private_access":self.open}

class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.db=self.root/"chart-lab-v03.sqlite";self.db.touch(mode=0o600)
        self.gate=Gate();self.lab=Lab(self.db,self.gate)
        self.rk=b"R"*32;self.sk=b"S"*32
        self.endpoint=Endpoint(self.lab,self.rk,self.sk)
    def test_replay_and_scope(self):
        now=int(time.time());q=envelope("new",{},now,self.rk)
        reply=self.endpoint.call(q,now)
        result=verify_reply(q,reply,self.sk,now)
        self.assertEqual(len(result["snapshot"]["bars"]),1200)
        self.assertFalse(result["order_authorized"])
        restarted=Endpoint(Lab(self.db,self.gate),self.rk,self.sk)
        with self.assertRaisesRegex(ValueError,"REPLAY"):restarted.call(q,now)
        with self.assertRaises(ValueError):self.endpoint.call(envelope("read",{},now-60,self.rk),now)
        with self.assertRaises(ValueError):self.endpoint.call(envelope("new",{},now,b"X"*32),now)
        with self.assertRaises(ValueError):verify_reply(q,{**reply,"request_sha":"0"*64},self.sk,now)
        self.gate.open=False
        with self.assertRaisesRegex(ValueError,"STORAGE_LOCKED"):self.endpoint.call(envelope("new",{},now,self.rk),now)
    def test_real_mtls_and_recovery(self):
        def run(*args):subprocess.run(["openssl",*args],cwd=self.root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        run("req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=QT fixture CA","-keyout","ca.key","-out","ca.crt")
        for name in ("server","client"):
            run("req","-newkey","rsa:2048","-nodes","-subj","/CN="+name,"-keyout",name+".key","-out",name+".csr")
            ext=self.root/(name+".ext");ext.write_text("subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\n" if name=="server" else "extendedKeyUsage=clientAuth\n")
            run("x509","-req","-in",name+".csr","-CA","ca.crt","-CAkey","ca.key","-CAcreateserial","-days","1","-extfile",ext.name,"-out",name+".crt")
        ca=str(self.root/"ca.crt");sc=str(self.root/"server.crt");sk=str(self.root/"server.key")
        ctx=client_context(ca,str(self.root/"client.crt"),str(self.root/"client.key"))
        s=make_server(("127.0.0.1",0),self.endpoint,ca,sc,sk)
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start()
        self.addCleanup(lambda:(s.shutdown(),s.server_close(),t.join()))
        url="https://127.0.0.1:"+str(s.server_port)+PATH
        client=RemoteLab(url,ctx,self.rk,self.sk,self.lab.assets)
        d=client.execute("new",{});sid=d["session"]
        cmd={"op":"select","args":{"range":[80,100]},"rev":0,"snapshot":d["snapshot"]["id"]}
        self.assertEqual(client.execute("command",{"session":sid,"command":cmd})["state"]["revision"],1)
        s.endpoint=Endpoint(Lab(self.db,self.gate),self.rk,self.sk)
        self.assertEqual(client.execute("read",{"session":sid})["state"]["revision"],1)
        badctx=ssl.create_default_context(cafile=ca)
        with self.assertRaises(RemoteUnavailable):RemoteLab(url,badctx,self.rk,self.sk,self.lab.assets).execute("read",{"session":sid})
        with self.assertRaises(RemoteUnavailable):RemoteLab(url,ctx,b"X"*32,self.sk,self.lab.assets).execute("read",{"session":sid})
        self.gate.open=False
        with self.assertRaises(RemoteUnavailable):client.execute("read",{"session":sid})

    def test_v06_study_transport(self):
        now=int(time.time());q=envelope("new",{},now,self.rk);d=verify_reply(q,self.endpoint.call(q,now),self.sk,now)
        self.assertEqual(d["study_capability"]["schema"],"qt.study-spec.v1")
        for i,name in enumerate(("RSI","EMA","BOLLINGER","MACD","ATR","MA_WIDTH","VOLUME_RATIO","CMF")):
            p=None if name in ("MACD","MA_WIDTH") else 20
            cmd={"op":"study_add","args":{"id":"s"+str(i),"spec":{"name":name,"label":name,"period":p,"expression":None}},"rev":i,"snapshot":d["snapshot"]["id"]}
            q=envelope("command",{"session":d["session"],"command":cmd},now,self.rk);d=verify_reply(q,self.endpoint.call(q,now),self.sk,now)
        self.assertEqual(len(d["studies"]),8);self.assertFalse(d["external_ai_authorized"])
