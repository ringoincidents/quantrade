"""Separate read-only status route on the installed mTLS backend.
All other routes remain handled by the original synthetic-only contract.
"""
import os,sys,stat,grp,time,re
from pathlib import Path
import sop_status_transport as s

def read_status(path=Path("/run/qt-sop-status/status.json")):
    gid=grp.getgrnam("qt-chart-lab").gr_gid
    parent=path.parent.lstat()
    s.require(stat.S_ISDIR(parent.st_mode) and parent.st_uid==0 and parent.st_gid==gid and stat.S_IMODE(parent.st_mode)==0o750)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        s.require(stat.S_ISREG(st.st_mode) and st.st_uid==0 and st.st_gid==gid and stat.S_IMODE(st.st_mode)==0o640 and st.st_nlink==1 and st.st_size<=s.MAX)
        raw=f.read(s.MAX+1)
    return s.decode(raw)

def check_v1(now):
    """Inspect the local v1 file only, under the caller's existing identity."""
    try:
        body = read_status()
        generated = body.get("generated_at")
        s.require(s.counter(generated, 2**40))
        s.validate(body, generated)
        if generated > now:
            return "FUTURE"
        return "STALE" if now - generated > 900 else "VALID_LOCAL_ONLY"
    except FileNotFoundError:
        return "MISSING"
    except PermissionError:
        return "ACCESS_DENIED"
    except (OSError, KeyError, ValueError, TypeError, OverflowError):
        return "UNSAFE_OR_MALFORMED"


def read_activity():
    # A failed or flags-off publish may leave an older, still fresh v2 file.
    # Require the matching v1 generation without rewriting either receipt.
    activity=read_status(Path("/run/qt-sop-status/status-v2.json"))
    s.require(isinstance(activity,dict) and s.canon(activity.get("base"))==s.canon(read_status()))
    return activity

def status_handler(remote):
    """Extend the installed Chart Lab handler without replacing its routes."""
    replay_guard=s.ReplayGuard(int(time.time()))
    class Handler(remote.Handler):
        def do_POST(self):
            if self.path not in (s.PATH,s.PATH_V2):return super().do_POST()
            if self.path==s.PATH_V2 and os.environ.get("QT_SOP_STATUS_V2_ENABLED")!="1":
                self.send_response(404);self.send_header("Content-Length","0");self.end_headers();return
            try:
                s.require(self.headers.get_content_type()=="application/json" and not self.headers.get("Transfer-Encoding"))
                lengths=self.headers.get_all("Content-Length") or []
                s.require(len(lengths)==1 and re.fullmatch(r"[0-9]{1,4}",lengths[0]))
                n=int(lengths[0]);s.require(0<n<=s.MAX)
                raw=self.rfile.read(n);s.require(len(raw)==n)
                obj=s.decode(raw)
                ep=self.server.endpoint
                s.require(ep.lab.ready())
                if self.path==s.PATH_V2:
                    body=s.canon(s.respond_v2(obj,None,ep.rk,ep.sk,read_activity,replay_guard=replay_guard))
                else:body=s.canon(s.respond(obj,int(time.time()),ep.rk,ep.sk,read_status))
                status=200
            except Exception:body=b'{"state":"REJECTED_OR_UNAVAILABLE"}';status=503
            self.send_response(status);self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
            self.end_headers();self.wfile.write(body)
    return Handler

def main():
    # Installed, pinned synthetic backend remains the implementation owner.
    sys.path.insert(0,"/opt/quantrade-chart-lab/verification/private-office")
    import chart_lab_remote as remote
    from chart_lab_office import Lab
    from storage_layout import runtime_gate
    from command_contract import read_key
    s.require(os.environ.get("QT_CHART_LAB_BACKEND_ENABLED")=="1")
    os.umask(0o077)
    path=os.environ["QT_CHART_LAB_DB"]
    lab=Lab(path,runtime_gate(os.environ,path))
    endpoint=remote.Endpoint(lab,read_key(os.environ["QT_CHART_LAB_REQUEST_KEY_FILE"]),read_key(os.environ["QT_CHART_LAB_RESPONSE_KEY_FILE"]))
    with remote.make_server((os.environ["QT_CHART_LAB_BIND"],int(os.environ["QT_CHART_LAB_PORT"])),endpoint,
            os.environ["QT_CHART_LAB_CA_FILE"],os.environ["QT_CHART_LAB_CERT_FILE"],os.environ["QT_CHART_LAB_TLS_KEY_FILE"]) as server:
        server.RequestHandlerClass=status_handler(remote)
        server.serve_forever()
if __name__ == "__main__":
    if sys.argv[1:] == ["--check-v1"]:
        state = check_v1(int(time.time()))
        print(s.canon({"local_v1":state, "signed_proof":False, "lab_ready_verified":False}).decode())
        raise SystemExit(0 if state == "VALID_LOCAL_ONLY" else 2)
    if sys.argv[1:]:
        raise SystemExit("UNSUPPORTED_ARGUMENT")
    main()
