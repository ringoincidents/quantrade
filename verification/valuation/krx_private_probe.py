"""Bounded owner-side KRX market-cap reconciliation. No stored vendor rows.

The default CLI does not contact KRX. Explicit private-use approval and existing
authorized credentials are required. Only sanitized status leaves the probe.
The underlying entitlement and finality are NOT proved by this program.
"""
from datetime import datetime,timezone
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
from urllib.error import HTTPError,URLError
import json,os,re,sys
from method_gate import require,time

SESSION="20261125"
URL="https://data-dbg.krx.co.kr/svc/apis/sto/stk_bydd_trd?basDd="+SESSION
SYMBOLS=("005930","005935")
CANDIDATES={"005930":(170700,166900),"005935":(134800,)}
MAX_BYTES=8_000_000
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def integer(x):
    require(isinstance(x,str) and 1<=len(x)<=32 and re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)",x) is not None,"INTEGER_SCHEMA")
    n=int(x.replace(",",""))
    require(0<n<=10**20,"POSITIVE_INTEGER")
    return n

def parse(payload):
    require(isinstance(payload,dict),"PAYLOAD_SCHEMA")
    rows=payload.get("OutBlock_1")
    require(isinstance(rows,list) and 1<=len(rows)<=5000 and all(isinstance(x,dict) for x in rows),"ROW_SCHEMA")
    results=[]
    for symbol in SYMBOLS:
        selected=[r for r in rows if r.get("ISU_CD")==symbol]
        require(len(selected)==1,"TARGET_ROW_COUNT")
        row=selected[0]
        require(row.get("BAS_DD")==SESSION and row.get("MKT_NM")=="KOSPI","SESSION_OR_MARKET")
        close,shares,cap=(integer(row.get(k)) for k in ("TDD_CLSPRC","LIST_SHRS","MKTCAP"))
        op,hi,lo=(integer(row.get(k)) for k in ("TDD_OPNPRC","TDD_HGPRC","TDD_LWPRC"))
        require(lo<=min(op,close)<=max(op,close)<=hi,"OHLC_ENVELOPE")
        require(close*shares==cap,"MARKET_CAP_IDENTITY")
        # Listed shares are NOT current net-of-treasury or diluted shares.
        results.append({"symbol":symbol,"close_krw":close,"listed_shares":shares,"listed_market_cap_krw":cap})
    return tuple(results)

def status_report(payload,*,retrieved_at):
    require(time(retrieved_at)>=time("2026-11-26T00:00:00+09:00"),"SESSION_NOT_COMPLETE")
    rows=parse(payload)
    comparisons=tuple(row["close_krw"] in CANDIDATES[row["symbol"]] for row in rows)
    require(len(comparisons)==2,"COMPARISON_COUNT")
    # No values, raw payload, hashes of small candidate sets, or selected
    # candidate identities are exported. Only validation status and counts.
    return {"schema":"qt_krx_private_probe_status_v1","session":SESSION,"retrieved_at":retrieved_at,"rows_validated":len(rows),"market_cap_identity":"PASS","candidate_comparison_performed":True,"candidate_match_results_exported":False,"status":"PASS_SCHEMA_AND_ARITHMETIC","raw_data_exported":False,"rights_verified":False,"official_close_finality_verified":False,"current_share_count_verified":False,"valuation_authorized":False,"trade_authorized":False}

def fetch_once(key,*,opener=None):
    require(isinstance(key,str) and bool(key.strip()) and len(key)<=512,"KEY_MISSING")
    op=opener or build_opener(ProxyHandler({}),NoRedirect())
    req=Request(URL,headers={"AUTH_KEY":key,"Accept":"application/json"})
    with op.open(req,timeout=15) as res:
        require(res.status==200,"HTTP_STATUS")
        raw=res.read(MAX_BYTES+1)
    require(len(raw)<=MAX_BYTES,"BODY_LIMIT")
    return json.loads(raw)

def main(args=None):
    args=sys.argv[1:] if args is None else args
    if args!=["--one-shot"] or os.environ.get("QT_KRX_PRIVATE_PROBE")!="APPROVED_NONCOMMERCIAL_PRIVATE":
        print("KRX_VALUATION_PROBE BLOCKED_APPROVAL");return 2
    # No key copied to GitHub, printed, persisted, or put into the URL.
    key=os.environ.get("KRX_API_KEY","")
    if not key:
        print("KRX_VALUATION_PROBE BLOCKED_KEY");return 2
    try:
        payload=fetch_once(key)
        report=status_report(payload,retrieved_at=datetime.now(timezone.utc).isoformat())
        print("KRX_VALUATION_PROBE "+json.dumps(report,sort_keys=True))
        return 0
    except HTTPError as e:
        print("KRX_VALUATION_PROBE HTTP_"+str(e.code));return 1
    except (URLError,TimeoutError,OSError,ValueError,TypeError,KeyError):
        print("KRX_VALUATION_PROBE BLOCKED_TRANSPORT_OR_VALIDATION");return 1
if __name__=="__main__":raise SystemExit(main())
