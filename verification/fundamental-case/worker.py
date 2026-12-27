"""Private, one fixed public filing work order per process; no model or orders."""
import json,os,socket,threading
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from case_pilot import Transport,analyze,KEYS,DartFundamentalObservationProvider,DartProviderConfig,FundamentalQuery
from research_link import Verifier,PATH,PORT,mac,response_message,validate
from work_lifecycle import Lifecycle

class Work:
    def __init__(self):
        self.lifecycle=Lifecycle()
        self.price_lock=threading.Lock()
        self.price_day=None
        self.attempts=0
        self.retry_at=0
        self.busy=False
        self.price_reference=None
        self.price_ready=threading.Event()
    def refresh_price(self,now=None):
        from price_reference import collect
        from price_packet import pack,KST,candidates
        at=now or datetime.now(timezone.utc)
        if os.getenv("QT_PRICE_DAILY_REFERENCE")!="1":return False
        try:sessions=candidates(at)
        except ValueError:return False
        day=at.astimezone(KST).date()
        with self.price_lock:
            if self.busy:return False
            slot=(day,sessions["KRX"],sessions["US"])
            if self.price_day!=slot:
                self.price_day=slot
                self.attempts=0
                self.retry_at=0
            if self.attempts>=3 or at.timestamp()<self.retry_at:return False
            # Cold starts can restore previous scheduled closes before 18:00 KST.
            # Space requests and preserve the last successful snapshot on failures.
            self.attempts+=1
            self.retry_at=at.timestamp()+(900 if self.attempts==1 else 10800)
            self.busy=True
            self.price_ready.clear()
        def task():
            try:
                rows=collect(at)
                from macro_reference import collect as collect_macro
                macro=collect_macro(candidates(at)["US"])
                completed=datetime.now(timezone.utc)
                if candidates(completed)!=candidates(at):raise ValueError("SESSION_ROLLOVER")
                packet=pack(rows,completed,macro)
                with self.price_lock:
                    def quality(p):
                        if not p or p["sessions"]!=sessions or (completed-datetime.fromisoformat(p["captured_at"])).total_seconds()>86400:return -1
                        k=p["rows"]["KRX_KOSPI"]
                        a=p["rows"]["MASSIVE_AAPL"]
                        return 2*bool(k.get("target_quote"))+2*(a.get("last")==sessions["US"])+int(a.get("state")=="OBSERVED_FEATURES")
                    score=quality(packet)
                    if score>=quality(self.price_reference):self.price_reference=packet
                    if score==5:self.attempts=3
                    print("QT_REFERENCE_COVERAGE",score,flush=True)
                print("QT_PRICE_DAILY_PACKET_READY",day.isoformat(),flush=True)
            except Exception:
                print("QT_PRICE_DAILY_BLOCKED",flush=True)
            finally:
                with self.price_lock:
                    self.busy=False
                    self.price_ready.set()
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
            r=analyze(p.query(FundamentalQuery(asset_id="KRX:005930",as_of=now.isoformat(),metric_keys=tuple(KEYS.values()),fiscal_period_end_from="2025-12-31",fiscal_period_end_to="2025-12-31")).observations)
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
