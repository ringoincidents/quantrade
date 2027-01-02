"""Bounded official reference parsers; no credentials or network in this module."""
from html.parser import HTMLParser
from datetime import date,datetime
from decimal import Decimal
import json,re
FX_URL="https://www.federalreserve.gov/releases/h10/hist/dat00_ko.htm"
FX_RIGHTS="https://www.federalreserve.gov/disclaimer.htm"
SEC_RIGHTS="https://www.sec.gov/about/webmaster-frequently-asked-questions"
class FXTable(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.rows=[];self.row=None;self.cell=None;self.text=[]
    def handle_starttag(self,tag,attrs):
        if tag=="tr":self.row=[]
        elif tag in ("td","th") and self.row is not None:self.cell=[]
    def handle_data(self,data):
        if self.cell is not None:self.cell.append(data)
        self.text.append(data)
    def handle_endtag(self,tag):
        if tag in ("td","th") and self.cell is not None:
            if self.row is not None:self.row.append("".join(self.cell).strip())
            self.cell=None
        elif tag=="tr" and self.row is not None:self.rows.append(self.row);self.row=None
def fx(raw):
    p=FXTable();p.feed(raw.decode("utf-8"))
    text=" ".join(" ".join(p.text).split())
    if "Historical Rates for the South Korean Won" not in text or "Rates in South Korean won per U.S. dollar" not in text:raise ValueError("FX_IDENTITY")
    m=re.search(r"Release Date:\s*(?:[A-Za-z]+,\s*)?([A-Za-z]+ \d{1,2}, \d{4})",text)
    if not m:raise ValueError("FX_RELEASE_DATE")
    release=datetime.strptime(m[1],"%B %d, %Y").date().isoformat()
    rows=[];seen=set()
    for row in p.rows:
        if len(row)!=2 or not re.fullmatch(r"\d{1,2}-[A-Z]{3}-\d{2}",row[0]):continue
        day=datetime.strptime(row[0],"%d-%b-%y").date().isoformat()
        if day<"2000-01-01" or day>release or day in seen:raise ValueError("FX_PERIOD")
        seen.add(day)
        if row[1]=="ND":continue
        if not re.fullmatch(r"\d+(?:\.\d+)?",row[1]) or Decimal(row[1])<=0:raise ValueError("FX_VALUE")
        rows.append(("KRW_PER_USD",day,str(Decimal(row[1])),"KRW/USD",release))
    if not rows:raise ValueError("FX_EMPTY")
    return rows
TAGS=("Assets","Liabilities","StockholdersEquity","RevenueFromContractWithCustomerExcludingAssessedTax","NetIncomeLoss","NetCashProvidedByUsedInOperatingActivities")
def sec(data,series):
    if not re.fullmatch(r"\d{10}",series) or str(data["cik"]).zfill(10)!=series:raise ValueError("SEC_CIK")
    rows={}
    for tag in TAGS:
        for r in data["facts"]["us-gaap"].get(tag,{}).get("units",{}).get("USD",[]):
            if r.get("form") not in ("10-K","10-K/A","10-Q","10-Q/A"):continue
            filed=date.fromisoformat(r["filed"]).isoformat();end=date.fromisoformat(r["end"]).isoformat()
            start=date.fromisoformat(r["start"]).isoformat() if "start" in r else ""
            if end>filed or (start and start>end) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}",r["accn"]):raise ValueError("SEC_FILING")
            v=r["val"]
            if type(v) is not int and not isinstance(v,Decimal):raise ValueError("SEC_VALUE")
            if not Decimal(v).is_finite():raise ValueError("SEC_VALUE")
            # Accession and filing day preserved; no guessed acceptance timestamp.
            key=(json.dumps([tag,start,r["accn"],r["form"]],separators=(",",":")),end)
            value=(key[0],end,format(Decimal(v),"f"),"USD",filed)
            if key in rows and rows[key]!=value:raise ValueError("SEC_CONFLICT")
            rows[key]=value
    if not rows:raise ValueError("SEC_EMPTY")
    return list(rows.values())
