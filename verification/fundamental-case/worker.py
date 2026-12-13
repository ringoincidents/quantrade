"""Private, one fixed public filing work order per process; no model or orders."""
import json,os,socket,threading
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from case_pilot import Transport,query_report,DartFundamentalObservationProvider,DartProviderConfig,collect_share_count_reference
from research_link import Verifier,PATH,PORT,mac,response_message,validate
from work_lifecycle import Lifecycle

class Work:
    def __init__(self):
        self.lifecycle=Lifecycle()
        self.price_lock=threading.Lock()
        self.price_day=None
        self.price_reference=None
        self.price_partial_reference=None
        self.price_ready=threading.Event()
    def refresh_price(self,now=None):
        from price_reference import allowed,collect
        from price_packet import pack,pack_short,KST,candidates
        at=now or datetime.now(timezone.utc)
        if not allowed(at):return False
        day=at.astimezone(KST).date()
        with self.price_lock:
            if self.price_day==day:return False
            self.price_day=day
            self.price_reference=None
            self.price_partial_reference=None
            self.price_ready.clear()
        def task():
            try:
                short_rows={}
                rows=collect(at,short_rows=short_rows)
                from macro_reference import collect as collect_macro
                macro=collect_macro(candidates(at)["US"])
                completed=datetime.now(timezone.utc)
                if candidates(completed)!=candidates(at):raise ValueError("SESSION_ROLLOVER")
                packet=pack(rows,completed,macro)
                partial=pack_short(short_rows,packet) if short_rows else None
                with self.price_lock:
                    if self.price_day==day:
                        self.price_reference=packet
                        self.price_partial_reference=partial
                print("QT_PRICE_DAILY_PACKET_READY",day.isoformat(),flush=True)
            except Exception:
                print("QT_PRICE_DAILY_BLOCKED",flush=True)
            finally:self.price_ready.set()
        threading.Thread(target=task,daemon=True).start()
        return True
    def run(self):
        return self.lifecycle.dispatch(self.collect)
    def collect(self):
        key=os.getenv("DART_API_KEY")
        t=Transport()
        try:
            if not key:raise ValueError("MISSING_KEY")
            now=datetime.now(timezone.utc)
            p=DartFundamentalObservationProvider(api_key=key,transport=t,config=DartProviderConfig(statement_scope="CFS",allow_ofs_fallback=False,max_list_pages=4,report_codes=("11011",)),now=lambda:now,corp_code_overrides={"005930":"00126380"})
            r=query_report(p,t,now)
            shares=collect_share_count_reference(t,r,key)
            if shares is not None:r["share_count_reference"]=shares
            r["observed_at"]=datetime.now(timezone.utc).isoformat()
            validate(r)
        except Exception:
            r={"state":"BLOCKED"}
        print("RESEARCH_WORK",r["state"],"requests",t.calls,flush=True)
        return r

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup();self.connection.settimeout(5)
    def log_message(self,*args):pass
    def reply(self,status,body=b"",sig=None):
        self.send_response(status);self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(body)))
        if sig:self.send_header("X-QT-Response-Signature",sig)
        self.end_headers()
        if body:self.wfile.write(body)
    def single(self,k):
        v=self.headers.get_all(k) or [];return v[0] if len(v)==1 else ""
    def do_GET(self):
        if self.path=="/health":return self.reply(200,b'{"alive":true}')
        if self.path!=PATH:return self.reply(404)
        stamp,nonce,sig=[self.single(k) for k in ("X-QT-Time","X-QT-Nonce","X-QT-Signature")]
        if not self.server.verifier.verify(stamp,nonce,sig):return self.reply(403)
        self.server.work.run()
        self.server.work.refresh_price()
        w=self.server.work.lifecycle.snapshot()
        r=w["report"]
        if r is not None:
            try:validate(r)
            except (ValueError,TypeError,KeyError):
                w["report"]=None
                w["report_sha256"]=None
                w["state"]="STALE"
        packet=getattr(self.server.work,"price_reference",None)
        if packet is not None:
            try:
                from price_packet import validate as validate_price
                w["price_reference"]=validate_price(packet)
            except (ValueError,TypeError,KeyError,OverflowError):pass
            if "price_reference" in w:
                try:
                    from price_packet import validate_short
                    partial=getattr(self.server.work,"price_partial_reference",None)
                    if partial is not None:w["price_partial_reference"]=validate_short(partial,w["price_reference"])
                except (ValueError,TypeError,KeyError,OverflowError):pass
        body=json.dumps(w,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        self.reply(200,body,mac(self.server.verifier.key,response_message(stamp,nonce,body)))
        print("RESEARCH_HANDOFF signed lifecycle",w["state"],flush=True)
    def do_POST(self):self.reply(405)

class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,key,work):
        super().__init__(address,Handler);self.verifier=Verifier(key);self.work=work

class PrivateServer(Server):
    address_family=socket.AF_INET6

if __name__=="__main__":
    key=os.getenv("OFFICE_RESEARCH_LINK_KEY","")
    work=Work()
    server=PrivateServer(("::",PORT),key,work)
    if server.verifier.key:
        work.run()
    print("RESEARCH_SERVER","READY" if server.verifier.key else "LOCKED",flush=True)
    if server.verifier.key and os.getenv("QT_PRICE_DAILY_REFERENCE")=="1":
        import time
        def schedule():
            while True:
                work.refresh_price()
                time.sleep(60)
        threading.Thread(target=schedule,daemon=True).start()
    server.serve_forever()
