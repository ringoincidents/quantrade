import tempfile,os,time,unittest,ssl,subprocess,threading
from functools import partial
from pathlib import Path
import stage_a_pull as s
import public_duty_projection as p
class Pull(unittest.TestCase):
    def test_restart_receipt_replay_and_tamper(self):
        now=int(time.time())
        with tempfile.TemporaryDirectory(prefix="qt-stage-a-") as d:
            root=Path(d)
            b={"schema":"QT_PUBLIC_OFFICE_PROJECTION_V1","environment":"SCENARIO","generated_at":now,"jobs":{k:{"state":"NOT_RUN","due":None,"archive":"NOT_VERIFIED","observed_at":None,"source_sha":None,"values":{}} for k in p.SERIES},"periods":{},"hq_unknown":None,"trade_authorized":False}
            path=root/"duty.json";path.write_bytes(p.canonical({"body":b,"sha256":p.digest(b)}));path.chmod(0o600)
            rk,sk=b"a"*48,b"b"*48
            meta=lambda n:{"audit":{"state":"PASS","at":now},"calendar":s.empty_calendar(),"cycle_state":"RECORDED","research":s.empty_research(),"hourly":{"state":"UNKNOWN","hour":None,"created_at":None}}
            src=s.Source(root,rk,sk,"SCENARIO",meta)
            def call(base,path,obj,ca):
                return src.offer(obj,int(time.time())) if path==s.OFFER else src.ack(obj,int(time.time()))
            for _ in range(2):
                client=s.Client("https://fixture.invalid:8443","fixture",rk,sk,"SCENARIO",call)
                self.assertEqual(client.view(now)["audit"]["state"],"PASS")
                src=s.Source(root,rk,sk,"SCENARIO",meta)
            db=src.db()
            try:self.assertEqual(db.execute("SELECT count(*) FROM receipts").fetchone()[0],1)
            finally:db.close()
            q=s.request("PULL","1"*32,now,rk);src.offer(q,now)
            with self.assertRaises(ValueError):src.offer(q,now)
            with self.assertRaises(ValueError):src.ack(s.request("ACK","1"*32,now,rk,"f"*64),now)
            with self.assertRaises(ValueError):src.offer(s.request("PULL","2"*32,now-121,rk),now)
            with self.assertRaises(ValueError):src.offer(s.request("PULL","3"*32,now,sk),now)

    def test_real_mutual_tls_and_persistent_ack(self):
        import stage_a_runtime as runtime
        with tempfile.TemporaryDirectory(prefix="qt-stage-a-") as d:
            root=Path(d);now=int(time.time())
            def openssl(*args):subprocess.run(["openssl",*args],cwd=d,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True,timeout=20)
            openssl("req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=Fixture CA","-addext","basicConstraints=critical,CA:TRUE","-keyout","ca.key","-out","ca.crt")
            for name,ext in (("server","subjectAltName=IP:127.0.0.1\nextendedKeyUsage=serverAuth\n"),("client","extendedKeyUsage=clientAuth\n")):
                openssl("req","-newkey","rsa:2048","-nodes","-subj","/CN="+name,"-keyout",name+".key","-out",name+".csr")
                (root/"ext").write_text(ext)
                openssl("x509","-req","-in",name+".csr","-CA","ca.crt","-CAkey","ca.key","-CAcreateserial","-days","1","-extfile","ext","-out",name+".crt")
            b={"schema":"QT_PUBLIC_OFFICE_PROJECTION_V1","environment":"SCENARIO","generated_at":now,"jobs":{k:{"state":"NOT_RUN","due":None,"archive":"NOT_VERIFIED","observed_at":None,"source_sha":None,"values":{}} for k in p.SERIES},"periods":{},"hq_unknown":None,"trade_authorized":False}
            file=root/"duty.json";file.write_bytes(p.canonical({"body":b,"sha256":p.digest(b)}));file.chmod(0o600)
            meta=lambda n:{"audit":{"state":"PASS","at":now},"calendar":s.empty_calendar(),"cycle_state":"RECORDED","research":s.empty_research(),"hourly":{"state":"UNKNOWN","hour":None,"created_at":None}}
            server=runtime.TLS(("127.0.0.1",0),runtime.Handler)
            server.source=s.Source(root,b"a"*48,b"b"*48,"SCENARIO",meta)
            server.context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);server.context.load_cert_chain(root/"server.crt",root/"server.key");server.context.load_verify_locations(cafile=root/"ca.crt");server.context.verify_mode=ssl.CERT_REQUIRED
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                ca=(root/"ca.crt").read_text();url="https://127.0.0.1:"+str(server.server_port)
                call=partial(s.https_call,client_cert=(root/"client.crt").read_text(),client_key=(root/"client.key").read_text())
                for _ in range(2):
                    c=s.Client(url,ca,b"a"*48,b"b"*48,"SCENARIO",call)
                    self.assertEqual(c.view(int(time.time()))["audit"]["state"],"PASS")
                with self.assertRaises(OSError):s.Client(url,ca,b"a"*48,b"b"*48,"SCENARIO").view(int(time.time()))
                with self.assertRaises(OSError):s.Client(url.replace("127.0.0.1","localhost"),ca,b"a"*48,b"b"*48,"SCENARIO",call).view(int(time.time()))
                db=server.source.db()
                try:
                    row=db.execute("SELECT sha,receipt FROM receipts").fetchall();self.assertEqual(len(row),1)
                    self.assertEqual(s.t.verify(__import__("json").loads(row[0][1]),b"b"*48)["projection_sha"],row[0][0])
                finally:db.close()
            finally:server.shutdown();server.server_close();thread.join(5)
