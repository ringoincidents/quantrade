"""Private gateway link-check service. No external requests; no broker access."""
import json
import os
import socket
import threading
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from link_transport import QUOTES,Verifier,PATH,PORT,FIXTURE,mac,response_message

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)
    def log_message(self,*args):
        pass
    def reply(self,status,body=b"",sig=None):
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Length",str(len(body)))
        if sig:
            self.send_header("X-QT-Response-Signature",sig)
        self.end_headers()
        if body:
            self.wfile.write(body)
    def single(self,name):
        v=self.headers.get_all(name) or []
        return v[0] if len(v)==1 else ""
    def do_GET(self):
        if self.path=="/health":
            self.reply(200,b'{"alive":true}')
            return
        if self.path not in (PATH,QUOTES):
            self.reply(404)
            return
        stamp,nonce,sig=[self.single(n) for n in ("X-QT-Time","X-QT-Nonce","X-QT-Signature")]
        result=self.server.verifier.verify(stamp,nonce,sig,self.path)
        if result!="PASS":
            self.reply(503 if result in ("LINK_KEY_NOT_CONFIGURED","BUSY") else 403)
            return
        body=json.dumps(quote_snapshot() if self.path==QUOTES else FIXTURE,sort_keys=True,separators=(",",":")).encode()
        self.reply(200,body,mac(self.server.verifier.key,response_message(stamp,nonce,body)))
    def do_POST(self):
        self.reply(405)

class Gateway(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,address,key):
        super().__init__(address,Handler)
        self.verifier=Verifier(key)

class PrivateGateway(Gateway):
    address_family=socket.AF_INET6

def verified_tls_proxy_candidate(url,*,connector=None):
    """Try TLS on the existing configured endpoint only, without credentials.
    Never downgrade TLS, disable certificate checks or scan other ports."""
    from urllib.parse import urlsplit,urlunsplit
    import ssl
    p=urlsplit(url)
    if p.scheme=="https":return url
    if p.scheme!="http" or not p.hostname or not p.port or not p.username or not p.password:
        raise ValueError("PROXY_CONFIGURATION_INVALID")
    if p.path not in ("","/") or p.query or p.fragment:
        raise ValueError("PROXY_CONFIGURATION_INVALID")
    context=ssl.create_default_context()
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    try:
        with (connector or socket.create_connection)((p.hostname,p.port),timeout=5) as connection:
            with context.wrap_socket(connection,server_hostname=p.hostname):pass
    except ssl.SSLCertVerificationError:
        raise ValueError("PROXY_TLS_CERTIFICATE_UNVERIFIED") from None
    except ssl.SSLError:
        raise ValueError("PROXY_TLS_HANDSHAKE_FAILED") from None
    except OSError:
        raise ValueError("PROXY_TLS_UNREACHABLE") from None
    return urlunsplit(("https",p.netloc,p.path,"",""))

def broker_read_probe(env,now=None,reader_factory=None,transport_factory=None):
    """One bounded, status-only actual read; never logs balances or IDs.
    Keep legacy signed synthetic link endpoint separate; no order route."""
    now=now or datetime.now(timezone.utc)
    if env.get("QT_BROKER_READ_PROBE")!="1" or not datetime(2026,12,7,tzinfo=timezone.utc)<=now<datetime(2026,12,7,15,tzinfo=timezone.utc):
        return "DISABLED"
    from broker_reader import BrokerReader,TLSProxyTransport,Blocked
    transport=None
    try:
        if not all(env.get(k) for k in ("PROXY_URL","TOSS_CLIENT_ID","TOSS_CLIENT_SECRET")):return "CREDENTIALS_MISSING"
        proxy=env["PROXY_URL"]
        if env.get("QT_BROKER_TLS_ENDPOINT_CHECK")=="1":
            try:proxy=verified_tls_proxy_candidate(proxy)
            except ValueError as exc:
                return str(exc) if str(exc) in ("PROXY_CONFIGURATION_INVALID","PROXY_TLS_CERTIFICATE_UNVERIFIED","PROXY_TLS_HANDSHAKE_FAILED","PROXY_TLS_UNREACHABLE") else "PROXY_TLS_UNAVAILABLE"
        transport=(transport_factory or TLSProxyTransport)(proxy)
        reader=(reader_factory or BrokerReader)(transport,env["TOSS_CLIENT_ID"],env["TOSS_CLIENT_SECRET"])
        snapshot=reader.refresh()
        if snapshot.get("source")!="TOSS_REST" or snapshot.get("order_authorized") is not False or snapshot.get("decision_authorized") is not False:return "PROJECTION_INVALID"
        return "OBSERVED_READ_ONLY"
    except Blocked as exc:
        import re
        reason=str(exc)
        if re.fullmatch(r"BROKER_HTTP_[1-5][0-9]{2}",reason) or reason in {
            "TLS_PROXY_REQUIRED","PROXY_CONFIGURATION_INVALID","CREDENTIALS_MISSING","EGRESS_MISMATCH",
            "TOKEN_SCHEMA_INVALID","TOKEN_ISSUE_COOLDOWN","TOKEN_EXPIRED","TRANSPORT_OR_PARSE_ERROR",
            "BROKER_SCHEMA_INVALID","INVALID_ACCOUNTS","INVALID_ACCOUNT_ID","DUPLICATE_ACCOUNT",
            "INVALID_HOLDINGS","INVALID_HOLDING","PAGINATION_UNVERIFIED","INVALID_NUMBER",
            "INVALID_MONEY","INVALID_BUYING_POWER","INVALID_FX","CURRENCY_MISMATCH",
            "CURRENCY_UNSUPPORTED","DUPLICATE_HOLDING","INVALID_TEXT","NEGATIVE_NUMBER",
            "INVALID_PNL","REFRESH_DEADLINE","SNAPSHOT_WINDOW_INVALID","RESPONSE_TOO_LARGE",
            "UNEXPECTED_CONTENT_ENCODING","HOLDINGS_LIMIT","REFRESH_BUSY"}:return reason
        return "READ_VALIDATION_BLOCKED"
    except Exception:return "READ_UNAVAILABLE"
    finally:
        if transport is not None:
            try:transport.close()
            except Exception:pass

import time
quote_lock=threading.Lock()
snapshot={"status":"PENDING"}
next_poll=0
reader=None


def clean_price(row):
    from decimal import Decimal
    code=row["symbol"]
    if code not in ("005930","AAPL") or row["currency"]!=("KRW" if code=="005930" else "USD"):raise ValueError()
    at=datetime.fromisoformat(row["timestamp"])
    age=(datetime.now(timezone.utc)-at).total_seconds()
    v=Decimal(str(row["lastPrice"]))
    if not -1<=age<=604800 or not v.is_finite() or not 0<v<=10**10 or v.as_tuple().exponent < -8:raise ValueError()
    return dict(symbol=code,currency=row["currency"],timestamp=at.isoformat(),price=str(v))


def collect_quotes():
    global reader,next_poll,snapshot
    from broker_reader import TLSProxyTransport,BrokerReader,EXPECTED_IP,HTTPStatus
    result={"status":"UNAVAILABLE"}
    try:
        if reader is None:
            proxy=verified_tls_proxy_candidate(os.environ["PROXY_URL"])
            reader=BrokerReader(TLSProxyTransport(proxy),os.environ["TOSS_CLIENT_ID"],os.environ["TOSS_CLIENT_SECRET"])
        reader.deadline=time.monotonic()+32
        if not reader.token or reader.clock()>=reader.expiry:
            if reader._request("GET","EGRESS")!=EXPECTED_IP:raise ValueError("EGRESS_MISMATCH")
        reader._ensure_token()
        rows=[]
        for symbol in ("005930","AAPL"):
            data=reader._request("GET","/api/v1/prices",headers={"Authorization":"Bearer "+reader.token},fields={"symbols":symbol})
            values=data["result"]
            if len(values)==1 and values[0]["symbol"]==symbol:rows.append(clean_price(values[0]))
        result={"status":"OBSERVED" if rows else "EMPTY","rows":rows}
    except Exception as e:
        if isinstance(e,HTTPStatus):result["status"]="HTTP_"+str(e.status)
        elif str(e) in ("PROXY_TLS_HANDSHAKE_FAILED","PROXY_TLS_CERTIFICATE_UNVERIFIED","PROXY_TLS_UNREACHABLE","EGRESS_MISMATCH","TOKEN_SCHEMA_INVALID","TRANSPORT_OR_PARSE_ERROR","PROXY_CONFIGURATION_INVALID"):
            result["status"]=str(e)
    finally:
        with quote_lock:
            snapshot=result
            next_poll=time.monotonic()+(10 if result.get("rows") else 600)
        print("QT_MARKET_ONLY",result["status"],flush=True)


def quote_snapshot():
    global next_poll
    with quote_lock:
        if time.monotonic()>=next_poll:
            next_poll=float("inf")
            threading.Thread(target=collect_quotes,daemon=True).start()
        return snapshot


if __name__=="__main__":
    key=os.environ.get("OFFICE_BROKER_LINK_KEY","")
    server=PrivateGateway(("::",PORT),key)
    print(json.dumps({"mode":"SYNTHETIC_LINK_ONLY","configuration":"READY" if server.verifier.key else "LOCKED","broker_connected":False}),flush=True)
    if server.verifier.key and os.getenv("QT_BROKER_READ_PROBE")=="1":
        def probe():
            print("QT_BROKER_READ_PROBE",broker_read_probe(os.environ),"order_authorized=false",flush=True)
        threading.Thread(target=probe,daemon=True).start()
    if server.verifier.key:quote_snapshot()
    server.serve_forever()
