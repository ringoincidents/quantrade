"""One bounded Vultr process: sequential 5-minute public cycle + HTTPS pull.
No concurrent candidate collector, no new timer on existing services, no HQ POST.
"""
import argparse,os,time,sys,ssl,json,shutil,subprocess,fcntl
from pathlib import Path
from datetime import datetime,timezone
from http.server import HTTPServer,BaseHTTPRequestHandler
from zoneinfo import ZoneInfo
import stage_a_cycle as cycle
import stage_a_pull as pull
import operations_audit as audit
import calendar_refresh
from command_contract import read_key
def resources():
    fields={k:int(v.split()[0])//1024 for k,v in (l.split(":",1) for l in Path("/proc/meminfo").read_text().splitlines()) if k in ("MemAvailable","SwapTotal","SwapFree")}
    return fields["MemAvailable"],fields["SwapTotal"]-fields["SwapFree"]
def calendar_tick(source,now,loader=calendar_refresh.fetch):
    day=datetime.fromtimestamp(now,ZoneInfo("Asia/Seoul")).date().isoformat()
    db=source.db()
    try:
        if db.execute("SELECT 1 FROM calendar WHERE day=?",(day,)).fetchone():return
        v={**pull.empty_calendar(),"state":"ATTEMPTED","checked_at":now}
        with db:db.execute("INSERT INTO calendar VALUES(?,?,?)",(day,pull.canonical(v).decode(),pull.digest(v)))
        try:
            ev=calendar_refresh.parse(loader(),datetime.fromtimestamp(now,timezone.utc))
            v={"state":"FETCHED","checked_at":now,"events":ev[:60],"truncated":len(ev)>60}
            pull.calendar_checked(v,now)
        except Exception:v={**pull.empty_calendar(),"state":"BLOCKED","checked_at":now}
        with db:db.execute("UPDATE calendar SET body=?,sha=? WHERE day=?",(pull.canonical(v).decode(),pull.digest(v),day))
    finally:db.close()
def calendar_view(source,now):
    db=source.db()
    try:
        row=db.execute("SELECT body,sha FROM calendar ORDER BY day DESC LIMIT 1").fetchone()
        if not row:return pull.empty_calendar()
        v=json.loads(row[0]);pull.require(pull.digest(v)==row[1],"CALENDAR_HASH");return pull.calendar_checked(v,now)
    finally:db.close()
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        try:
            pull.require(self.path in (pull.OFFER,pull.ACK) and self.headers.get("Content-Type")=="application/json" and not self.headers.get("Transfer-Encoding"),"REQUEST")
            n=int(self.headers.get("Content-Length","0"));pull.require(0<n<=4096,"REQUEST_SIZE")
            raw=self.rfile.read(n);v=json.loads(raw);pull.require(pull.canonical(v)==raw,"REQUEST_CANONICAL")
            now=int(time.time())
            out=self.server.source.offer(v,now) if self.path==pull.OFFER else self.server.source.ack(v,now)
            body=pull.canonical(out);code=200
        except Exception:body=b'{"state":"REJECTED_OR_UNAVAILABLE"}';code=503
        self.send_response(code);self.send_header("Content-Type","application/json");self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store");self.end_headers();self.wfile.write(body)
class TLS(HTTPServer):
    timeout=1
    def get_request(self):
        s,a=super().get_request()
        try:
            s.settimeout(4);return self.context.wrap_socket(s,server_side=True),a
        except BaseException:s.close();raise
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);a=p.parse_args()
    os.umask(0o077);root=cycle.root_path(a.root)
    pull.require(os.getenv("QT_STAGE_A_RUNTIME_ENABLED")=="1" and os.getenv("QT_STAGE_A_PUBLIC_ENABLED")=="1","RUNTIME_DISABLED")
    fd=os.open(root/"runtime.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600);fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    stage_state="NOT_RUN"
    def metadata(now):
        av={"state":"UNKNOWN","at":None}
        try:
            db=audit.open_readonly(root/"audit.sqlite")
            try:
                r=db.execute("SELECT at,body,digest FROM audits ORDER BY at DESC LIMIT 1").fetchone()
                if r:
                    v=audit.verified(r[1],r[2]);pull.require(v["checked_at"]==r[0],"AUDIT_TIME");av={"state":v["state"],"at":r[0]}
            finally:db.close()
        except Exception:pass
        return {"audit":av,"calendar":calendar_view(source,now),"cycle_state":stage_state}
    source=pull.Source(root,read_key(root/"pull-request.key"),read_key(root/"pull-receipt.key"),"PUBLIC_REFERENCE",metadata)
    server=TLS((os.environ["QT_STAGE_A_BIND"],int(os.environ["QT_STAGE_A_PORT"])),Handler)
    server.source=source;server.context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);server.context.minimum_version=ssl.TLSVersion.TLSv1_2;server.context.load_cert_chain(root/"tls.crt",root/"tls.key")
    _,initial_swap=resources();next_tick=0
    try:
        while True:
            if time.monotonic()>=next_tick:
                next_tick=time.monotonic()+300
                avail,swap=resources()
                pull.require(avail>=300 and swap<=initial_swap+64 and shutil.disk_usage(root).free>=5*1024**3,"RESOURCE_STOP")
                r=subprocess.run(["/usr/bin/systemctl","is-active","qt-public-duty.timer","qt-operations-audit.timer","qt-audit-hq-prepare.timer","squid.service"],capture_output=True,text=True,timeout=5)
                pull.require(r.returncode==0 and r.stdout.splitlines()==["active"]*4,"EXISTING_HEALTH_STOP")
                try:
                    cycle.cycle(root,int(time.time()),"PUBLIC_REFERENCE");stage_state="RECORDED"
                except Exception:stage_state="BLOCKED"
                try:calendar_tick(source,int(time.time()))
                except Exception:stage_state="BLOCKED"
                print(json.dumps({"stage_a_cycle":stage_state,"trade_authorized":False}),flush=True)
            server.handle_request()
    finally:server.server_close();os.close(fd)
if __name__=="__main__":main()
