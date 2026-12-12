"""Bounded credentialed macro reference contracts. No actual request by default.
Rights and entitlement are caller-attested and must be reviewed before activation.
"""
import json,re
from datetime import date
from decimal import Decimal
from urllib.parse import urlencode,quote
from urllib.request import Request,build_opener,HTTPRedirectHandler
from reference_store import number,MAX_BODY
def require(ok,reason):
    if not ok:raise ValueError(reason)
def day(v):
    require(isinstance(v,str) and date.fromisoformat(v).isoformat()==v,"INVALID_DAY");return v
def contract(provider,series,secret,*,start,end,rights_confirmed=False,entitlement_confirmed=False):
    require(rights_confirmed is True and entitlement_confirmed is True,"SOURCE_RIGHTS_OR_ENTITLEMENT_UNCONFIRMED")
    require(isinstance(secret,str) and re.fullmatch(r"[A-Za-z0-9_-]{8,128}",secret),"SOURCE_KEY_MISSING")
    start,end=day(start),day(end);require(start<=end and (date.fromisoformat(end)-date.fromisoformat(start)).days<=366,"SOURCE_WINDOW")
    if provider=="ALFRED" and series=="DGS10":
        return "https://api.stlouisfed.org/fred/series/observations?"+urlencode({"series_id":series,"api_key":secret,"file_type":"json","observation_start":start,"observation_end":end,"realtime_start":start,"realtime_end":end,"output_type":1,"limit":10000})
    if provider=="ECOS" and series=="722Y001:0101000:D:PERCENT":
        return "https://ecos.bok.or.kr/api/StatisticSearch/"+quote(secret,safe="")+"/json/kr/1/1000/722Y001/D/"+start.replace("-","")+"/"+end.replace("-","")+"/0101000"
    if provider=="BEA" and series=="T10101:1:Q":
        return "https://apps.bea.gov/api/data?"+urlencode({"UserID":secret,"method":"GetData","datasetname":"NIPA","TableName":"T10101","Frequency":"Q","Year":",".join(str(x) for x in range(int(start[:4]),int(end[:4])+1)),"ResultFormat":"JSON"})
    raise ValueError("SOURCE_SERIES_NOT_ADMITTED")
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
def fetch(provider,series,secret,*,start,end,rights_confirmed=False,entitlement_confirmed=False):
    url=contract(provider,series,secret,start=start,end=end,rights_confirmed=rights_confirmed,entitlement_confirmed=entitlement_confirmed)
    # No URLs, keys or underlying HTTP exceptions in reports.
    try:
        with build_opener(NoRedirect()).open(Request(url,headers={"Accept":"application/json","User-Agent":"QuanTrade reference"}),timeout=10) as r:
            if r.status!=200 or r.geturl()!=url:raise ValueError()
            raw=r.read(MAX_BODY+1)
        require(0<len(raw)<=MAX_BODY,"SOURCE_SIZE")
        return raw
    except Exception:raise ValueError("SOURCE_REQUEST_FAILED") from None
def normalize(provider,series,data):
    rows=[]
    if provider=="ALFRED" and series=="DGS10":
        obs=data["observations"]
        require(data.get("count")==len(obs) and data.get("offset")==0,"ALFRED_INCOMPLETE_PAGE")
        for r in obs:
            at=day(r["date"]);first=day(r["realtime_start"]);last=day(r["realtime_end"])
            require(at<=first<=last,"ALFRED_VINTAGE")
            if r["value"]==".":continue
            rows.append((json.dumps([series,first,last],separators=(",",":")),at,number(r["value"]),"PERCENT",first))
    elif provider=="ECOS" and series=="722Y001:0101000:D:PERCENT":
        obj=data["StatisticSearch"];items=obj["row"]
        require(obj["list_total_count"]==len(items),"ECOS_INCOMPLETE_PAGE")
        for r in items:
            require(r["STAT_CODE"]=="722Y001" and r["ITEM_CODE1"]=="0101000" and r["UNIT_NAME"]=="%","ECOS_IDENTITY_OR_UNIT")
            t=r["TIME"];require(re.fullmatch(r"\d{8}",t) is not None,"ECOS_PERIOD")
            at=day(t[:4]+"-"+t[4:6]+"-"+t[6:])
            rows.append((series,at,number(r["DATA_VALUE"]),"PERCENT",None))
    elif provider=="BEA" and series=="T10101:1:Q":
        obj=data["BEAAPI"]["Results"];require("Error" not in obj,"BEA_ERROR")
        for r in obj["Data"]:
            if r["LineNumber"]!="1":continue
            require(r["TableName"]=="T10101" and r["CL_UNIT"]=="Percent" and r["UNIT_MULT"]=="0","BEA_IDENTITY_OR_UNIT")
            m=re.fullmatch(r"(\d{4})Q([1-4])",r["TimePeriod"]);require(m is not None,"BEA_PERIOD")
            at=f"{m[1]}-{(int(m[2])-1)*3+1:02d}-01"
            rows.append((series,at,number(r["DataValue"]),"PERCENT",None))
    else:raise ValueError("SOURCE_SERIES_NOT_ADMITTED")
    require(bool(rows),"SOURCE_EMPTY")
    return rows
