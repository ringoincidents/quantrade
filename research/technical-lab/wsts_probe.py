# Official public workbook, descriptive snapshot only. No raw retention.
import hashlib, io, json, urllib.request, urllib.error, zipfile
from openpyxl import load_workbook
URL="https://www.wsts.org/esraCMS/extension/media/f/WST/7849/WSTS-Historical-Billings-Report-Sep_2026.xlsx"
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
def acquire():
    req=urllib.request.Request(URL,headers={"User-Agent":"QuanTrade-research-source-probe/0.1"})
    with urllib.request.build_opener(NoRedirect).open(req,timeout=20) as r:
        if r.status!=200: raise ValueError("HTTP status")
        if r.headers.get_content_type() not in ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","application/octet-stream"): raise ValueError("content type")
        b=r.read(2_000_001)
    if len(b)>2_000_000: raise ValueError("body limit")
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        if len(z.infolist())>100 or sum(x.file_size for x in z.infolist())>20_000_000: raise ValueError("zip limit")
        if "xl/workbook.xml" not in z.namelist(): raise ValueError("not xlsx")
    return b
def inspect(b):
    wb=load_workbook(io.BytesIO(b),read_only=True,data_only=True,keep_links=False)
    result=[]
    try:
        for s in wb:
            if s.max_row>2000 or s.max_column>200: raise ValueError("sheet bounds")
            samples=[]
            for row in s.iter_rows(min_row=1,max_row=min(18,s.max_row),max_col=min(18,s.max_column)):
                samples.append([{"cell":c.coordinate,"value":str(c.value)[:140]} for c in row if c.value is not None])
            result.append({"title":s.title,"rows":s.max_row,"cols":s.max_column,"sample":samples})
    finally: wb.close()
    return {"status":"SOURCE_SCHEMA_ONLY","sha256":hashlib.sha256(b).hexdigest(),"bytes":len(b),"sheets":result}
if __name__=="__main__":
    print(json.dumps(inspect(acquire()),ensure_ascii=False))
