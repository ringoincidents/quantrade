"""Opt-in same-origin Chart Lab candidate; existing Office Auth is authoritative.

Synthetic data only. A separate, pre-provisioned owner-only DB on an approved
encrypted mount is required. No fallback or storage provisioning. No live data,
provider, account, order or paid inference. Stage A is explicitly excluded.
"""
import importlib.util
import json
import re
import sqlite3
import threading
from pathlib import Path
from urllib.parse import urlsplit
import storage_layout

PREFIX="/chart-lab"
ASSETS=Path(__file__).resolve().parents[1]/"chart-lab-native"
MAX_BODY=20000
MAX_SESSIONS=20
MAX_REV=200
SESSION=re.compile(r"[0-9a-f]{32}")

def load_engine(root):
    spec=importlib.util.spec_from_file_location("qt_chart_lab_native_engine",root/"engine.py")
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

class Lab:
    def __init__(self,path,gate,assets=ASSETS):
        self.path=Path(path);self.gate=gate;self.assets=Path(assets)
        self.lock=threading.RLock()
        if not self.ready():raise ValueError("CHART_STORAGE_LOCKED")
        self.engine=load_engine(self.assets)
        self.store=self.engine.Store(str(self.path))
    def ready(self):
        return bool(self.gate and self.path.name in ("chart-lab-v03.sqlite","chart-lab-v06.sqlite") and self.path.is_file()
                    and self.gate.check(self.path).get("private_access"))
    def document(self):
        raw=(self.assets/"index.html").read_text(encoding="utf-8")
        marker='<script src="/renderer.bundle.js"></script><script>'
        head,js=raw.split(marker)
        code,end=js.split("</script>",1)
        code=code.replace("const token='__TOKEN__';","",1).replace(",\'X-Local-Token\':token","",1)
        code=code.replace("fetch(path,","fetch('/chart-lab'+path,",1).replace("qt_session_v03","qt_office_chart_session_v03")
        if "__TOKEN__" in code or "X-Local-Token" in code or "fetch('/chart-lab'+path," not in code:
            raise ValueError("UI_CONTRACT")
        return (head+'<p><a href="/workspace?space=lab">기존 업무실로 돌아가기</a></p>'
                '<script src="/chart-lab/renderer.bundle.js"></script><script src="/chart-lab/workspace.js"></script>'+end,code)
    def execute(self,op,d):
        if not isinstance(d,dict):raise ValueError("BODY")
        with self.lock:
            if not self.ready():raise ValueError("CHART_STORAGE_LOCKED")
            if op=="route" and set(d)=={"text"}:return self.engine.route(d["text"])
            if op=="new" and not d:
                with self.store.connect() as db:
                    if db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]>=MAX_SESSIONS:raise ValueError("SESSION_LIMIT")
                return self.store.read(self.store.create())
            sid=d.get("session")
            if not isinstance(sid,str) or not SESSION.fullmatch(sid):raise ValueError("SESSION")
            if op=="read" and set(d)=={"session"}:return self.store.read(sid)
            if op in ("command","mock") and set(d)=={"session","command"}:
                cmd=d["command"]
                if not isinstance(cmd,dict) or type(cmd.get("rev")) is not int or not 0<=cmd["rev"]<MAX_REV:raise ValueError("REV_LIMIT")
                if op=="mock" and cmd.get("op")!="interpret":raise ValueError("MOCK_SCOPE")
                return self.store.apply(sid,cmd,"mock_ai" if op=="mock" else "founder_fixture")
            raise ValueError("OP_DENIED")

def configure(server,env):
    # Not a new authority: reuse existing private storage acceptance and mount gate.
    if server.stage_source or server.stage_receiver or not server.auth.ready:
        raise ValueError("CHART_LAB_SCOPE")
    if env.get("QT_CHART_LAB_REMOTE_ENABLED")=="1":
        import chart_lab_remote as remote
        from command_contract import read_key
        if env.get("QT_CHART_LAB_DB"):raise ValueError("LOCAL_REMOTE_CONFLICT")
        ctx=remote.client_context(env["QT_CHART_LAB_CA_FILE"],env["QT_CHART_LAB_CERT_FILE"],env["QT_CHART_LAB_TLS_KEY_FILE"])
        return remote.RemoteLab(env["QT_CHART_LAB_BACKEND_URL"],ctx,
                                read_key(env["QT_CHART_LAB_REQUEST_KEY_FILE"]),
                                read_key(env["QT_CHART_LAB_RESPONSE_KEY_FILE"]),ASSETS)
    path=env.get("QT_CHART_LAB_DB","")
    if not path or not Path(path).is_absolute():raise ValueError("CHART_DB_PATH")
    return Lab(path,storage_layout.runtime_gate(env,path))

def handle(h,method):
    if h.server.stage_source or h.server.stage_receiver:
        return h.send(503,b"STAGE_A_ROUTE_DISABLED","text/plain")
    if not h.preflight():return
    if not h.auth.active(h.session()):
        return h.send(401,b'{"error":"UNAUTHORIZED"}',"application/json")
    lab=getattr(h.server,"chart_lab",None)
    if lab is None or not lab.ready():return h.send(503,b'{"state":"CHART_LAB_LOCKED"}',"application/json")
    u=urlsplit(h.path)
    if u.query or u.fragment:return h.send(404,b"Not found","text/plain")
    try:
        if method=="GET":
            if u.path==PREFIX:return h.workspace_send(200,lab.document()[0],"text/html; charset=utf-8")
            if u.path==PREFIX+"/workspace.js":return h.workspace_send(200,lab.document()[1],"application/javascript")
            if u.path==PREFIX+"/renderer.bundle.js":
                return h.workspace_send(200,(lab.assets/"renderer.bundle.js").read_text(encoding="utf-8"),"application/javascript")
            return h.send(404,b"Not found","text/plain")
        if h.headers.get_all("Origin")!=[h.auth.origin]:return h.send(403,b'{"error":"ORIGIN"}',"application/json")
        lengths=h.headers.get_all("Content-Length") or []
        if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,5}",lengths[0]) or h.headers.get("Transfer-Encoding") or h.headers.get_content_type()!="application/json":raise ValueError("BODY")
        n=int(lengths[0])
        if not 0<n<=MAX_BODY:raise ValueError("SIZE")
        raw=h.rfile.read(n)
        if len(raw)!=n:raise ValueError("BODY")
        op=u.path.removeprefix(PREFIX+"/")
        out=lab.execute(op,json.loads(raw))
        return h.workspace_send(200,lab.engine.canon(out),"application/json")
    except __import__("chart_lab_remote").RemoteUnavailable:
        return h.send(503,b'{"state":"CHART_BACKEND_UNAVAILABLE_OR_UNCERTAIN"}',"application/json")
    except (ValueError,KeyError,TypeError,IndexError,AssertionError,OSError,sqlite3.Error):
        # Never return arbitrary user text or storage paths in errors.
        return h.send(400,b'{"error":"RESEARCH_REQUEST_REJECTED"}',"application/json")
