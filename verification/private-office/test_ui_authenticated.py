import unittest,threading,http.client,json
from urllib.parse import urlencode
import ui_authenticated as u
import server as legacy
class AuthUI(unittest.TestCase):
    def setUp(self):
        self.host="test.up.railway.app";self.origin="https://"+self.host;self.token="a"*48
        self.server=u.Server(("127.0.0.1",0),legacy.Auth(self.token,self.origin))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.cookie=None
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def request(self,path,method="GET",body=None,extra=None):
        h={"Host":self.host}
        if self.cookie:h["Cookie"]=self.cookie
        h.update(extra or {})
        c=http.client.HTTPConnection("127.0.0.1",self.server.server_address[1],timeout=10)
        try:
            c.request(method,path,body=body,headers=h);r=c.getresponse();return r.status,dict(r.getheaders()),r.read().decode()
        finally:c.close()
    def login(self):
        status,h,_=self.request("/login","POST",urlencode({"token":self.token}),{"Origin":self.origin,"Content-Type":"application/x-www-form-urlencoded"})
        self.assertEqual(status,303)
        self.assertIn("HttpOnly",h["Set-Cookie"])
        self.cookie=h["Set-Cookie"].split(";")[0]
    def test_signed_daily_export_and_replay(self):
        import daily_pull as d
        import time
        from unittest.mock import patch
        k="b"*64
        self.server.daily_pull_verifier=d.Verifier(k)
        stamp=str(int(time.time()));nonce="c"*32
        sig=d.mac(d.key_bytes(k),d.request_message(stamp,nonce))
        h={"X-QT-Time":stamp,"X-QT-Nonce":nonce,"X-QT-Signature":sig}
        self.assertEqual(self.request(d.PATH)[0],403)
        with patch("server.research_report",return_value={"state":"WORKER_UNAVAILABLE"}),patch("time.sleep"):
            status,headers,body=self.request(d.PATH,extra=h)
        self.assertEqual(status,200)
        raw=body.encode()
        self.assertEqual(headers["X-QT-Response-Signature"],d.mac(d.key_bytes(k),d.reply_message(stamp,nonce,raw)))
        obj=json.loads(body)
        self.assertEqual(obj["status"],"UNAVAILABLE")
        self.assertFalse(obj["order_authorized"])
        self.assertEqual(self.request(d.PATH,extra=h)[0],403)
    def test_versioned_daily_export_is_opt_in_and_domain_bound(self):
        import daily_pull as d
        import time
        from datetime import datetime,timezone,date,timedelta
        from unittest.mock import patch
        from price_packet import pack,pack_short,LABELS
        from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED
        at=datetime(2026,12,7,10,30,tzinfo=timezone.utc)
        core=pack({k:{"state":"VALIDATION_BLOCKED"} for k in LABELS},at)
        dates=[date(2026,12,4)-timedelta(days=i) for i in range(100)]
        first=[x for x in dates if x.weekday()<5 and x not in ANNUAL_US_CLOSED][60].isoformat()
        row={"state":"OBSERVED_SHORT_FEATURES","bars":61,"first":first,"last":"2026-12-04",
             "features":{"close":100.,"return20":.1,"return60":.2,"volatility20":.3,"drawdown60":-.1},
             "long_blocker":"LONG_SESSION_COVERAGE"}
        partial=pack_short({"MASSIVE_SPY":row},core)
        report={"price_reference":core,"price_partial_reference":partial}
        k="b"*64
        self.server.daily_pull_verifier=d.Verifier(k)
        def headers(nonce,version):
            stamp=str(int(time.time()))
            return {"X-QT-Time":stamp,"X-QT-Nonce":nonce,"X-QT-Signature":d.mac(d.key_bytes(k),d.request_message(stamp,nonce,version=version))}
        h=headers("1"*32,2)
        with patch.dict("os.environ",{"QT_DAILY_REFERENCE_V2_ENABLED":"0"}):
            self.assertEqual(self.request(d.PATH_V2,extra=h)[0],404)
        with patch.dict("os.environ",{"QT_DAILY_REFERENCE_V2_ENABLED":"1"}),patch("server.research_report",return_value=report),patch("ui_authenticated.datetime") as clock:
            clock.now.return_value=at
            self.assertEqual(self.request(d.PATH_V2,extra=headers("2"*32,1))[0],403)
            status,meta,body=self.request(d.PATH_V2,extra=h)
            self.assertEqual(status,200)
            self.assertEqual(meta["X-QT-Response-Signature"],d.mac(d.key_bytes(k),d.reply_message(h["X-QT-Time"],h["X-QT-Nonce"],body.encode(),version=2)))
            obj=d.validate_v2(json.loads(body),at)
            self.assertEqual(obj["price_partial_reference"],partial)
            self.assertFalse(obj["decision_authorized"])
            self.assertEqual(self.request(d.PATH_V2,extra=h)[0],403)
            status,_,body=self.request(d.PATH,extra=headers("3"*32,1))
            self.assertEqual(status,200)
            self.assertNotIn("price_partial_reference",json.loads(body))
            self.assertEqual(json.loads(body)["schema"],d.V1_SCHEMA)
    def test_private_routes_stay_locked_without_storage(self):
        self.assertEqual(self.request("/chart-lab")[0],303)
        self.login()
        self.assertEqual(self.request("/chart-lab")[0],503)
        self.assertIsNone(self.server.available_manual_db())
    def test_sop_clock_auth_and_truthfulness(self):
        from datetime import datetime
        import sop_clock
        now=datetime.fromisoformat("2026-12-08T20:50:00+09:00")
        v=sop_clock.project(now)
        self.assertEqual(v["actual_execution"],"UNVERIFIED")
        self.assertEqual(v["current"],[])
        self.assertEqual(v["next"]["start"],"21:30")
        v=sop_clock.project(datetime.fromisoformat("2026-12-09T00:30:00+09:00"))
        self.assertTrue(any("1차" in r["name"] for r in v["current"]))
        self.assertEqual(self.request("/workspace/sop-clock")[0],401)
        self.login()
        status,h,b=self.request("/workspace/sop-clock")
        self.assertEqual(status,200)
        self.assertEqual(json.loads(b)["actual_execution"],"UNVERIFIED")
        self.assertIn("no-store",h["Cache-Control"])
        for space in ("office","field","lab"):
            page=self.request("/workspace?space="+space)[2]
            self.assertIn('id="qt-sop-clock"',page)
            self.assertIn("실제 업무 실행 미확인",page)
    def test_actual_status_remains_owner_authenticated(self):
        import time
        from unittest.mock import patch
        from types import SimpleNamespace
        from sop_status_transport import ROLES,SCHEMA
        self.server.chart_lab=SimpleNamespace()
        p={"schema":SCHEMA,"generated_at":int(time.time()),"report_at":int(time.time())-1,
           "issuer_count":2,"reference_cells":4,"required_cells":99,"roles":{r:"BLOCKED" for r in ROLES},
           "attempt_count":3,"accepted":0,"order_authorized":False}
        with patch("sop_status_transport.fetch",return_value=p) as fetch:
            self.assertEqual(self.request("/workspace/sop-clock")[0],401)
            fetch.assert_not_called()
            self.login()
            result=json.loads(self.request("/workspace/sop-clock")[2])
            self.assertEqual(result["actual_execution"],"LOCAL_REFERENCE_RECEIPT")
            self.assertEqual(result["local_status"],p)
            self.assertIn("실제 기관 연구 원장",self.request("/workspace?space=office")[2])
        with patch("sop_status_transport.fetch",side_effect=OSError):
            self.assertIsNone(json.loads(self.request("/workspace/sop-clock")[2])["local_status"])

    def test_owner_status_diagnostic_is_bounded_and_never_a_receipt(self):
        import ssl
        from urllib.error import HTTPError, URLError
        from unittest.mock import patch
        self.server.chart_lab=object()
        cases=[
            (HTTPError("https://private.example",503,"private",{},None),"REMOTE_UNAVAILABLE"),
            (HTTPError("https://private.example",403,"private",{},None),"HTTP_REJECTED"),
            (URLError(ssl.SSLError("private")),"TLS_REJECTED"),
            (TimeoutError("private"),"TIMEOUT"),
            (URLError("private"),"TRANSPORT_UNAVAILABLE"),
            (ValueError("private"),"CONTRACT_REJECTED"),
            (http.client.IncompleteRead(b"private"),"CONTRACT_REJECTED"),
        ]
        for code in u.sop_status.StatusFailure.CODES:
            cases.append((u.sop_status.StatusFailure(code),code))
        cases.append((u.sop_status.StatusFailure("private"),"CONTRACT_REJECTED"))
        self.assertEqual(self.request("/workspace/sop-clock")[0],401)
        self.login()
        with patch.dict("os.environ",{"QT_SOP_STATUS_V2_ENABLED":"0"}):
            for exc,code in cases:
                with self.subTest(code=code),patch("sop_status_transport.fetch",side_effect=exc):
                    status,_,raw=self.request("/workspace/sop-clock")
                    self.assertEqual(status,200)
                    body=json.loads(raw)
                    self.assertIsNone(body["local_status"])
                    self.assertNotEqual(body["actual_execution"],"LOCAL_REFERENCE_RECEIPT")
                    self.assertIn(code,body["execution_text"])
                    self.assertNotIn("private",raw)

    def test_compact_groups_preserve_routes_and_default_closed(self):
        from html.parser import HTMLParser
        class Groups(HTMLParser):
            def __init__(self):
                super().__init__();self.depth=0;self.groups=0;self.links=[];self.ids=[]
            def handle_starttag(self,tag,attrs):
                attrs=dict(attrs)
                if tag=="details":
                    self.depth+=1
                    if attrs.get("class")=="qt-fold":
                        self.groups+=1
                        if "open" in attrs:raise AssertionError("group default open")
                if tag=="a":self.links.append((attrs.get("href"),self.depth))
                if "id" in attrs:self.ids.append(attrs["id"])
            def handle_endtag(self,tag):
                if tag=="details":self.depth-=1
        self.login()
        for space in ("field","lab","office"):
            status,_,raw=self.request("/workspace?space="+space)
            self.assertEqual(status,200)
            p=Groups();p.feed(raw)
            self.assertGreaterEqual(p.groups,2)
            self.assertEqual(p.depth,0)
            self.assertEqual(len(p.ids),len(set(p.ids)))
            self.assertTrue({"qt-sop-clock","qt-unknown","qt-connected","qt-generation"} <= set(p.ids))
            self.assertEqual(len(p.links),len({h for h,_ in p.links}))
            for href,_ in p.links:
                if href.startswith("/workspace/detail?path="):
                    path=u.parse_qs(u.urlsplit(href).query)["path"][0]
                    self.assertTrue(path in u.PATHS or path.startswith(("date:","research:")),path)
            if space=="office":
                self.assertEqual(sum(h=="/assets/manual" for h,_ in p.links),1)
                self.assertIn(("/workspace/detail?path=%2Foperations",0),p.links)
                self.assertIn("qt-role-HQ",p.ids)
                self.assertIn("qt-actual-report",p.ids)
                self.assertTrue(any(h=="/assets/manual/transactions" and depth>0 for h,depth in p.links))

    def test_unauthenticated(self):
        for path in ("/","/workspace?space=office","/legacy"):
            self.assertEqual(self.request(path)[0],303)
        for path in ("/workspace.js","/workspace/detail?path=%2Fassets","/workspace/detail?path=%2Finbox%2Flive","/api/portfolio"):
            self.assertEqual(self.request(path)[0],401)
    def test_authenticated_shell_and_preserved_legacy(self):
        self.login()
        for path in ("/","/workspace?space=lab","/workspace?space=office"):
            status,h,b=self.request(path)
            self.assertEqual(status,200);self.assertIn("인증 업무실",b)
            self.assertIn("script-src 'self'",h["Content-Security-Policy"])
            self.assertIn("no-store",h["Cache-Control"])
            self.assertIn("/workspace/detail",b)
            self.assertNotIn("기존 인증 업무실에서 열기",b)
        self.assertEqual(self.request("/workspace.js")[0],200)
        self.assertIn("투자 업무 대장",self.request("/legacy")[2])
        self.assertEqual(self.request("/assets")[0],200)
        self.assertEqual(self.request("/api/portfolio")[0],503)
    def test_detail_and_logout(self):
        self.login()
        for path in ("/assets","/performance","/lab","/reports","/records","/market/sources","date:2026-12-10"):
            status,h,b=self.request("/workspace/detail?"+urlencode({"path":path}))
            self.assertEqual(status,200,path);self.assertIn("title",json.loads(b))
            self.assertIn("no-store",h["Cache-Control"])
        self.assertEqual(self.request("/workspace/detail?path=%2Fapi%2Flink-check")[0],404)
        self.assertEqual(self.request("/workspace/detail?path=https%3A%2F%2Fexample.com")[0],404)
        self.assertEqual(self.request("/logout","POST","",{"Origin":self.origin})[0],303)
        self.assertEqual(self.request("/workspace/detail?path=%2Fperformance")[0],401)
    def test_host_origin_checks(self):
        self.assertEqual(self.request("/workspace",extra={"Host":"wrong.example"})[0],403)
        self.assertEqual(self.request("/login","POST",urlencode({"token":self.token}),{"Origin":"https://wrong.example","Content-Type":"application/x-www-form-urlencoded"})[0],403)
    def test_public_projection_in_existing_nav_and_auth(self):
        import tempfile,os,time
        from pathlib import Path
        import public_duty_projection as p
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/"duty.json";at=int(time.time())
            row={"state":"COLLECTED","due":at-60,"archive":"VERIFIED_LOCAL_READBACK","observed_at":__import__("datetime").datetime.fromtimestamp(at-30,__import__("datetime").timezone.utc).isoformat(),"source_sha":"a"*64,"values":{"UST_PAR_2Y":{"date":"2026-01-01","value":"4.12"},"UST_PAR_10Y":{"date":"2026-01-01","value":"4.56"}}}
            body={"schema":"QT_PUBLIC_OFFICE_PROJECTION_V1","environment":"SCENARIO","generated_at":at,"jobs":{"UST_PAR":row,"BLS_V1":{"state":"BLOCKED","due":at-10,"archive":"NOT_VERIFIED","observed_at":None,"source_sha":None,"values":{}}},"periods":{},"hq_unknown":1,"trade_authorized":False}
            f.write_bytes(p.canonical({"body":body,"sha256":p.digest(body)}));f.chmod(0o600)
            self.server.projection_file=f;self.server.projection_uid=os.getuid()
            self.assertEqual(self.request("/workspace?space=field")[0],303)
            self.login()
            self.assertIn("4.12",self.request("/workspace?space=field")[2])
            self.assertIn("합성 검증",self.request("/workspace?space=field")[2])
            self.assertIn("HQ 전달 불확실",self.request("/workspace?space=office")[2])
            f.write_bytes(b"corrupt")
            self.assertIn("공개 업무 원장 미설정 또는 검증 실패",self.request("/workspace?space=field")[2])
    def test_stage_a_authenticated_projection_restart_replay(self):
        import tempfile,time
        from pathlib import Path
        import stage_a_transport as s
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"stage-a-receipts.sqlite";now=int(time.time())
            keys=(b"a"*32,b"b"*32)
            row={"state":"BLOCKED","due":None,"archive":"NOT_VERIFIED","observed_at":None,"source_sha":None,"values":{}}
            body={"schema":"QT_PUBLIC_OFFICE_PROJECTION_V1","environment":"SCENARIO","generated_at":now,"jobs":{"UST_PAR":row,"BLS_V1":row},"periods":{},"hq_unknown":7,"trade_authorized":False}
            body["research"]=[{"id":"fixture-lab","state":"REVIEW_REQUIRED","deadline":"2026-11-29T00:00:00Z","trials":{"FAILED":1},"derivative_count":1,"adopted":False}]
            obj=s.envelope(body,now,keys[0])
            def post(x):return self.request(s.PATH,"POST",s.p.canonical(x),{"Content-Type":"application/json"})
            self.assertEqual(post(obj)[0],503)
            self.server.stage_receiver=s.Receiver(path,*keys,"SCENARIO")
            self.assertEqual(post({**obj,"signature":"invalid"})[0],400)
            status,_,raw=post(obj);self.assertEqual(status,200)
            self.assertFalse(s.verify_receipt(obj,json.loads(raw),keys[1])["holdings_acceptance_verified"])
            self.server.stage_receiver=s.Receiver(path,*keys,"SCENARIO")
            self.assertEqual(post(obj)[0],200)
            self.assertEqual(post(s.envelope({**body,"generated_at":now-1},now,keys[0]))[0],400)
            self.assertEqual(post(s.envelope({**body,"hq_unknown":8},now,keys[0]))[0],400)
            self.login();self.assertIn("HQ 전달 불확실",self.request("/workspace?space=office")[2])
            self.assertIn("합성 검증",self.request("/workspace?space=field")[2])
            self.assertIn("fixture-lab",self.request("/workspace?space=lab")[2])
            self.assertIn("REVIEW_REQUIRED",self.request("/workspace?space=lab")[2])
            from unittest.mock import patch
            with patch.dict(u.os.environ,QT_ENTRY_REPORT_ENABLED="1"):
                self.assertNotIn("종가 검토 보고서",self.request("/workspace?space=office")[2])
                self.assertNotIn("종가 검토 ·",self.request("/workspace/detail?path=%2Freports")[2])
    def test_organization_and_report_receipt(self):
        import time
        from types import SimpleNamespace
        from unittest.mock import patch
        from sop_status_transport import ROLES,SCHEMA
        self.server.chart_lab=SimpleNamespace()
        now=int(time.time())
        p={"schema":SCHEMA,"generated_at":now,"report_at":now-86401,
           "issuer_count":2,"reference_cells":4,"required_cells":99,"roles":{r:"BLOCKED" for r in ROLES},
           "attempt_count":3,"accepted":0,"order_authorized":False}
        p["roles"]["DATA"]="PARTIAL_REFERENCE"
        def detail(path):return self.request("/workspace/detail?"+urlencode({"path":path}))
        with patch("sop_status_transport.fetch",return_value=p) as fetch:
            self.assertEqual(detail("/operations")[0],401)
            fetch.assert_not_called()
            self.login()
            status,_,raw=detail("/operations")
            self.assertEqual(status,200)
            h=json.loads(raw)["html"]
            for label in ("참고 분석 기록","차단 기록","이전 기록","현재 실행 여부는 미확인"):
                self.assertIn(label,h)
            for path in ("/operations/live/DATA","/reports","/inbox"):
                status,_,raw=detail(path)
                self.assertEqual(status,200)
                self.assertIn("실제 업무 결과 수신 상태",json.loads(raw)["html"])
            h=json.loads(detail("/operations/scenario")[2])["html"]
            self.assertIn("훈련 예시",h)
            self.assertNotIn("실제 업무 결과 수신 상태",h)
        with patch("sop_status_transport.fetch",return_value=dict(p,generated_at=now-901,report_at=now-902)):
            self.assertIn("실제 원장 미연결 또는 검증 실패",json.loads(detail("/operations")[2])["html"])
        with patch("sop_status_transport.fetch",side_effect=OSError):
            self.assertIn("실제 원장 미연결 또는 검증 실패",json.loads(detail("/reports")[2])["html"])

    def test_activity_v2_auth_and_fallback(self):
        import time
        from types import SimpleNamespace
        from unittest.mock import patch
        import sop_status_transport as s
        now=int(time.time())
        p={"schema":s.SCHEMA,"generated_at":now,"report_at":now-1,
           "issuer_count":2,"reference_cells":4,"required_cells":99,"roles":{r:"BLOCKED" for r in s.ROLES},
           "attempt_count":3,"accepted":0,"order_authorized":False}
        activity={"schema":s.SCHEMA_V2,"base":p,"attempts":[{"role":"DATA","state":"BLOCKED","checked_at":now-2}]}
        self.server.chart_lab=SimpleNamespace()
        with patch.dict("os.environ",{"QT_SOP_STATUS_V2_ENABLED":"1"}),patch("sop_status_transport.fetch_v2",return_value=activity) as fetch:
            self.assertEqual(self.request("/workspace/sop-clock")[0],401)
            fetch.assert_not_called()
            self.login()
            result=json.loads(self.request("/workspace/sop-clock")[2])
            self.assertEqual(result["attempts"],activity["attempts"])
            self.assertEqual(result["local_status"],p)
            self.assertIn("실제 업무 활동 기록",self.request("/workspace?space=office")[2])
        with patch.dict("os.environ",{"QT_SOP_STATUS_V2_ENABLED":"1"}),patch("sop_status_transport.fetch_v2",side_effect=OSError),patch("sop_status_transport.fetch",return_value=p):
            result=json.loads(self.request("/workspace/sop-clock")[2])
            self.assertIsNone(result["attempts"])
            self.assertEqual(result["local_status"],p)
            self.assertEqual(result["activity_transport"],"V2_UNAVAILABLE_V1_FALLBACK")
        with patch.dict("os.environ",{"QT_SOP_STATUS_V2_ENABLED":"0"}),patch("sop_status_transport.fetch_v2") as fetch,patch("sop_status_transport.fetch",return_value=p):
            body=json.loads(self.request("/workspace/sop-clock")[2])
            self.assertEqual(set(body),{"as_of","current","next","actual_execution","execution_text","local_status"})
            fetch.assert_not_called()

    def test_truncated_status_response_keeps_explicit_unavailable_state(self):
        from unittest.mock import patch
        self.server.chart_lab=object()
        self.login()
        with patch.dict("os.environ",{"QT_SOP_STATUS_V2_ENABLED":"1"}), \
             patch("sop_status_transport.fetch_v2",side_effect=http.client.IncompleteRead(b"private")), \
             patch("sop_status_transport.fetch",side_effect=http.client.BadStatusLine("private")):
            status,_,raw=self.request("/workspace/sop-clock")
            self.assertEqual(status,200)
            self.assertNotIn("private",raw)
            body=json.loads(raw)
            self.assertEqual(body["activity_transport"],"V2_UNAVAILABLE")
            self.assertIsNone(body["local_status"])
            self.assertIsNone(body["attempts"])

    def test_activity_v2_signature_and_privacy(self):
        import time
        import sop_status_transport as s
        now=int(time.time());rk=b"a"*32;sk=b"b"*32
        p={"schema":s.SCHEMA,"generated_at":now,"report_at":None,"issuer_count":0,"reference_cells":0,"required_cells":0,
           "roles":{r:"UNAVAILABLE" for r in s.ROLES},"attempt_count":1,"accepted":0,"order_authorized":False}
        activity={"schema":s.SCHEMA_V2,"base":p,"attempts":[{"role":"DATA","state":"BLOCKED","checked_at":now-2}]}
        guard=s.ReplayGuard(now-1)
        obj=s.request_v2(now,rk);reply=s.respond_v2(obj,now,rk,sk,lambda:activity,replay_guard=guard)
        self.assertEqual(s.verify_v2(obj,reply,now,sk),activity)
        with self.assertRaises(ValueError):s.respond_v2(obj,now,rk,sk,lambda:activity,replay_guard=guard)
        with self.assertRaises(ValueError):s.respond_v2(s.request(now,rk),now,rk,sk,lambda:activity,replay_guard=guard)
        with self.assertRaises(ValueError):s.verify_v2(s.request_v2(now,rk),reply,now,sk)
        for bad in (dict(activity["attempts"][0],account_id="private"),dict(activity["attempts"][0],state="RUNNING"),dict(activity["attempts"][0],checked_at=now+1)):
            with self.assertRaises(ValueError):s.validate_v2(dict(activity,attempts=[bad]),now)

    def test_report_summary_is_owner_only_and_separate_from_v1(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        import sop_status_transport as s
        now=int(datetime_for_report().timestamp())
        p={"schema":s.SCHEMA,"generated_at":now,"report_at":now-1,"issuer_count":2,"reference_cells":4,"required_cells":99,
           "roles":{r:"BLOCKED" for r in s.ROLES},"attempt_count":0,"accepted":0,"order_authorized":False}
        missing={"codes":["CASH"],"other_count":1}
        report={"report_at":now-1,"date":__import__("datetime").datetime.fromtimestamp(now-1,__import__("zoneinfo").ZoneInfo("Asia/Seoul")).date().isoformat(),"state":"REFERENCE_ONLY_BLOCKED_DECISION","broker_observation_at":now-2,
                "market_archive_present":True,"blockers":missing,"departments":{r:{"state":"BLOCKED","missing":missing} for r in s.ROLES},"decision_authorized":False,"order_authorized":False}
        activity={"schema":s.SCHEMA_V2,"base":p,"attempts":[],"report":report}
        s.validate_v2(activity,now)
        self.server.chart_lab=SimpleNamespace()
        with patch.dict("os.environ",{"QT_SOP_STATUS_V2_ENABLED":"1","QT_SOP_REPORT_SUMMARY_ENABLED":"1"}),patch("sop_status_transport.fetch_v2",return_value=activity) as fetch:
            self.assertEqual(self.request("/workspace/detail?path=%2Freports")[0],401)
            fetch.assert_not_called()
            self.login()
            for path in ("/reports","/inbox"):
                status,_,raw=self.request("/workspace/detail?"+urlencode({"path":path}))
                self.assertEqual(status,200)
                self.assertIn("실제 일일 업무보고",json.loads(raw)["html"])
                self.assertIn("CASH",json.loads(raw)["html"])
            # The polling endpoint deliberately never serializes report content.
            self.assertNotIn("report",json.loads(self.request("/workspace/sop-clock")[2]))
        for bad in (dict(report,positions=["private"]),dict(report,blockers={"codes":["PRIVATE_SYMBOL"],"other_count":0}),dict(report,order_authorized=True)):
            with self.assertRaises(ValueError):s.validate_v2(dict(activity,report=bad),now)

def datetime_for_report():
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Seoul"))

class ProjectionQualityTests(unittest.TestCase):
    def test_quality_is_explicit_and_counts_are_bound(self):
        import time
        import sop_status_transport as s
        now=int(time.time())
        base={"schema":s.SCHEMA,"generated_at":now,"report_at":None,"issuer_count":0,"reference_cells":0,"required_cells":0,
              "roles":{r:"UNAVAILABLE" for r in s.ROLES},"attempt_count":2,"accepted":0,"order_authorized":False}
        body={"schema":s.SCHEMA_V2,"base":base,"attempts":[{"role":"DATA","state":"BLOCKED","checked_at":now}],
              "quality":{"attempts_rejected":1,"execution_rejected":0,"report_rejected":False}}
        self.assertEqual(s.validate_v2(body,now),body)
        for bad in (dict(body["quality"],attempts_rejected=0),dict(body["quality"],execution_rejected=1),dict(body["quality"],report_rejected=True)):
            with self.assertRaises(ValueError):s.validate_v2(dict(body,quality=bad),now)

class ExecutionContractTests(unittest.TestCase):
    def test_execution_intervals_fail_closed(self):
        import time
        import sop_status_transport as s
        now=int(time.time())
        base={"schema":s.SCHEMA,"generated_at":now,"report_at":None,"issuer_count":0,"reference_cells":0,"required_cells":0,
           "roles":{r:"UNAVAILABLE" for r in s.ROLES},"attempt_count":0,"accepted":0,"order_authorized":False}
        row={"role":"DATA","state":"START_ONLY","started_at":now-5,"ended_at":None}
        body={"schema":s.SCHEMA_V2,"base":base,"attempts":[],"execution":[row]}
        self.assertEqual(s.validate_v2(body,now),body)
        for bad in (dict(row,state="RUNNING"),dict(row,ended_at=now),dict(row,work_order_id="private"),
                    dict(row,state="BLOCKED",ended_at=now+1),dict(row,state="FAILED",ended_at=now-6)):
            with self.assertRaises(ValueError):s.validate_v2(dict(body,execution=[bad]),now)
        s.validate_v2(dict(body,execution=[dict(row,state="BLOCKED",ended_at=now-2)]),now)
        stale=dict(row,started_at=now-901)
        with self.assertRaises(ValueError):s.validate_v2(dict(body,execution=[stale]),now)
        s.validate_v2(dict(body,execution=[dict(stale,state="END_UNCONFIRMED_STALE")]),now)
        with self.assertRaises(ValueError):s.validate_v2(dict(body,execution=[dict(row,state="END_UNCONFIRMED_STALE")]),now)

    def test_replay_guard_restart_capacity_concurrency_clock(self):
        from concurrent.futures import ThreadPoolExecutor
        import sop_status_transport as s
        guard=s.ReplayGuard(100,capacity=1)
        def reserve():
            try:guard.reserve("a",101,101);return True
            except ValueError:return False
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(pool.map(lambda _:reserve(),range(8))),1)
        with self.assertRaises(ValueError):guard.reserve("b",101,101)
        guard.reserve("b",161,161)
        with self.assertRaises(ValueError):guard.reserve("c",160,160)
        with self.assertRaises(ValueError):guard.reserve("c",222,222)
        fresh=s.ReplayGuard(101)
        with self.assertRaises(ValueError):fresh.reserve("a",101,102)
        fresh.reserve("new",102,102)


class OrgActivity(unittest.TestCase):
    def test_office_hierarchy_has_one_node_per_role(self):
        for tree in (u.organization(),u.fragment("/operations")[1]):
            self.assertLess(tree.index("qt-chief"),tree.index("qt-leads"))
            self.assertLess(tree.index("qt-leads"),tree.index("qt-branches"))
            for role in u.sop_status.ROLES:
                self.assertEqual(tree.count('data-office="'+role+'"'),1)
            self.assertIn("독립 거부권",tree)
            self.assertIn("독립 직보",tree)
            self.assertEqual(tree.count("data-qt-requests"),1)

    def test_live_slots_and_scenario_isolation(self):
        page=u.home("office")
        if isinstance(page,bytes):page=page.decode()
        for role in u.sop_status.ROLES:
            slot='data-qt-last="'+role+'"'
            self.assertEqual(page.count(slot),1)
            self.assertEqual(u.fragment("/operations")[1].count(slot),1)
            self.assertIn('data-qt-history="'+role+'"',u.fragment("/operations/live/"+role)[1])
            self.assertNotIn("data-qt-history",u.fragment("/operations/scenario/"+role)[1])
        self.assertNotIn("data-qt-requests",u.fragment("/operations/scenario")[1])
        self.assertNotIn("data-qt-last",u.fragment("/operations/scenario")[1])

    def test_clock_privacy_and_feature_gates(self):
        import time
        from unittest.mock import patch
        from types import SimpleNamespace
        host=AuthUI()
        host.setUp()
        self.addCleanup(host.tearDown)
        host.server.chart_lab=SimpleNamespace()
        now=int(time.time())
        base=dict(schema=u.sop_status.SCHEMA,generated_at=now,report_at=now-10,
                  issuer_count=1,reference_cells=1,required_cells=2,
                  roles={r:"BLOCKED" for r in u.sop_status.ROLES},attempt_count=1,accepted=0,order_authorized=False)
        activity=dict(schema=u.sop_status.SCHEMA_V2,base=base,
                      attempts=[dict(role="DATA",state="BLOCKED",checked_at=now-3)],
                      execution=[dict(role="DATA",state="FAILED",started_at=now-6,ended_at=now-2)])
        def clock():return json.loads(host.request("/workspace/sop-clock")[2])
        with patch.dict(u.os.environ,QT_SOP_STATUS_V2_ENABLED="1",QT_SOP_EXECUTION_ENABLED="0"),patch.object(u.sop_status,"fetch_v2",return_value=activity) as fetch,patch.object(u.sop_status,"fetch",return_value=base):
            self.assertEqual(host.request("/workspace/sop-clock")[0],401)
            fetch.assert_not_called()
            host.login()
            self.assertIsNone(clock()["execution"])
            u.os.environ["QT_SOP_EXECUTION_ENABLED"]="1"
            self.assertEqual(clock()["execution"],activity["execution"])
            u.os.environ["QT_SOP_WORK_TRACE_ENABLED"]="0"
            activity["execution"][0]["trace"]=dict(work="0123456789abcdef",receiver="TECH",
                requires=["current_quotes"],missing=[],cause="INPUT")
            self.assertNotIn("trace",clock()["execution"][0])
            u.os.environ["QT_SOP_WORK_TRACE_ENABLED"]="1"
            self.assertEqual(clock()["execution"],activity["execution"])
            activity["quality"]=dict(attempts_rejected=0,execution_rejected=0,report_rejected=False)
            activity["requests"]=dict(rows=[],rejected=0)
            u.os.environ["QT_SOP_REQUESTS_ENABLED"]="0"
            self.assertNotIn("requests",clock())
            u.os.environ["QT_SOP_REQUESTS_ENABLED"]="1"
            self.assertEqual(clock()["requests"],activity["requests"])
            u.os.environ["QT_SOP_WORK_TRACE_ENABLED"]="0"
            self.assertNotIn("requests",clock())
            activity["execution"][0]["private"]="hidden"
            self.assertIsNone(clock()["execution"])
            u.os.environ["QT_SOP_STATUS_V2_ENABLED"]="0"
            self.assertNotIn("attempts",clock())

if __name__=="__main__":unittest.main()
