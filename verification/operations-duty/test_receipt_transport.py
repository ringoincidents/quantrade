import sqlite3,tempfile,unittest
from pathlib import Path
import receipt_transport as r
import hq_bridge as h
import duty as core
import public_duty as public
from test_public_duty import fixture,at
class Receipt(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/"receipt.sqlite"
        self.now=at(8);self.k=b"a"*32;self.ack=b"b"*32
        d=core.open_db(":memory:");public.init(d);h.init(d);public.tick(d,at(7,10),fixture);public.tick(d,self.now,fixture)
        self.report=h.project(__import__("json").loads(d.execute("SELECT payload FROM public_reports ORDER BY hour DESC LIMIT 1").fetchone()[0]));d.close()
        self.request=r.envelope(self.report,"a"*32,self.now,self.k)
    def test_restart_retry_and_same_report_new_envelope(self):
        db=r.open_store(self.path);v=r.receive(db,self.request,self.k,self.ack,self.now);db.close()
        db=r.open_store(self.path)
        try:
            self.assertEqual(v,r.receive(db,self.request,self.k,self.ack,self.now+1))
            self.assertFalse(r.verify_receipt(self.request,v,self.ack)["holdings_acceptance_verified"])
            new=r.envelope(self.report,"b"*32,self.now+301,self.k)
            r.receive(db,new,self.k,self.ack,self.now+301)
            self.assertEqual(db.execute("SELECT count(*) FROM public_reports_received").fetchone()[0],1)
            self.assertEqual(db.execute("SELECT count(*) FROM public_receipts").fetchone()[0],2)
            with self.assertRaises(ValueError):r.receive(db,self.request,self.k,self.ack,self.now+300)
        finally:db.close()
    def test_wrong_key_scope_replay_and_receipt(self):
        db=r.open_store(self.path)
        try:
            with self.assertRaises(ValueError):r.receive(db,self.request,b"c"*32,self.ack,self.now)
            with self.assertRaises(ValueError):r.receive(db,self.request,self.k,self.k,self.now)
            v=r.receive(db,self.request,self.k,self.ack,self.now)
            other=r.envelope(self.report,"a"*32,self.now+1,self.k)
            with self.assertRaisesRegex(ValueError,"REQUEST_ID_CONFLICT"):r.receive(db,other,self.k,self.ack,self.now+1)
            with self.assertRaises(ValueError):r.verify_receipt(other,v,self.ack)
            with self.assertRaises(ValueError):r.exchange("http://localhost"+r.PATH,self.request,self.ack)
            with self.assertRaises(ValueError):r.envelope({**self.report,"private":"x"},"b"*32,self.now,self.k)
        finally:db.close()

    def test_sender_receipt_persisted_not_holdings_acceptance(self):
        db=r.open_store(self.path)
        try:v=r.receive(db,self.request,self.k,self.ack,self.now)
        finally:db.close()
        p=Path(self.tmp.name)/"sender.sqlite"
        db=r.open_store(p)
        try:
            x=r.record_sender_receipt(db,self.request,v,self.ack)
            self.assertFalse(x["holdings_acceptance_verified"])
            r.record_sender_receipt(db,self.request,v,self.ack)
            self.assertEqual(db.execute("SELECT count(*) FROM public_sender_receipts").fetchone()[0],1)
        finally:db.close()
        db=r.open_store(p)
        try:self.assertEqual(db.execute("SELECT count(*) FROM public_sender_receipts").fetchone()[0],1)
        finally:db.close()

    def test_two_process_https_restart_and_persistent_sender(self):
        import multiprocessing as mp,subprocess,ssl,time
        folder=Path(self.tmp.name);cert=folder/"cert.pem";key=folder/"key.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-addext","subjectAltName=IP:127.0.0.1","-keyout",str(key),"-out",str(cert)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
        ctx=ssl.create_default_context(cafile=str(cert))
        request=r.envelope(self.report,"c"*32,int(time.time()),self.k)
        sender=r.open_store(folder/"sender-https.sqlite")
        self.addCleanup(sender.close)
        for _ in range(2):
            parent,child=mp.get_context("fork").Pipe(duplex=False)
            def receiver():
                parent.close()
                srv=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);srv.load_cert_chain(str(cert),str(key))
                r.serve(self.path,self.k,self.ack,0,tls_context=srv,ready=child.send)
            proc=mp.get_context("fork").Process(target=receiver);proc.start();child.close()
            try:
                self.assertTrue(parent.poll(8),"receiver startup")
                url="https://127.0.0.1:"+str(parent.recv())+r.PATH
                receipt=r.exchange(url,request,self.ack,tls_context=ctx)
                self.assertEqual(r.record_sender_receipt(sender,request,receipt,self.ack)["state"],"DURABLY_RECEIVED")
                with self.assertRaises(Exception):r.exchange(url,request,self.ack)
            finally:
                parent.close();proc.terminate();proc.join(5)
                if proc.is_alive():proc.kill();proc.join(5)
        self.assertEqual(sender.execute("SELECT count(*) FROM public_sender_receipts").fetchone()[0],1)
        db=r.open_store(self.path)
        try:self.assertEqual(db.execute("SELECT count(*) FROM public_reports_received").fetchone()[0],1)
        finally:db.close()
