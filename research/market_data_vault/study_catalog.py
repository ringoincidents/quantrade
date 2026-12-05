"""Bounded, causal study specifications for synthetic research. No code execution."""
import math,re,json,hashlib
import indicators as I
VERSION="qt.study-spec.v1"
MAX_STUDIES=8
MAX_NODES=15
MAX_DEPTH=4
CATALOG={
 "SMA":("SMA:v1","price",("value",),20),
 "EMA":("EMA:SMA_SEED:v1","price",("value",),20),
 "RSI":("RSI:WILDER_NEUTRAL_FLAT:v1","panel",("value",),14),
 "ATR":("ATR:WILDER:v1","panel",("value",),14),
 "MACD":("MACD:EMA_SMA_SEED:v1","panel",("line","signal","histogram"),None),
 "BOLLINGER":("BOLLINGER:POP_STD:v1","price",("mid","upper","lower"),20),
 "VOLUME_RATIO":("VOLUME_RATIO:PRIOR_WINDOW:v1","panel",("value",),20),
 "CMF":("CMF:FLAT_ZERO:v1","panel",("value",),20),
 "MA_WIDTH":("MA_GEOMETRY:MEAN_NORMALIZED:v1","panel",("width","width_change"),None),
 "PRICE_RANGE":("PRICE_GEOMETRY:PRIOR_WINDOW:v1","panel",("range_fraction",),20),
}
def req(v,err):
 if not v:raise ValueError(err)
def period(p):req(type(p) is int and 1<=p<=400,"STUDY_PERIOD");return p
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def leaf(node):
 req(isinstance(node,dict) and set(node)=={"kind","name","period","output"} and node["kind"]=="study","STUDY_LEAF")
 name=node["name"];req(isinstance(name,str) and name in CATALOG,"STUDY_NAME")
 definition,pane,outputs,default=CATALOG[name]
 req(node["output"] in outputs,"STUDY_OUTPUT")
 if default is None:req(node["period"] is None,"STUDY_FIXED_PARAMS")
 else:period(node["period"])
 return definition
def validate_expr(node,depth=0,budget=None):
 if budget is None:budget=[MAX_NODES]
 budget[0]-=1;req(budget[0]>=0 and depth<=MAX_DEPTH and isinstance(node,dict),"EXPRESSION_BUDGET")
 kind=node.get("kind")
 if kind=="study":leaf(node)
 elif kind=="constant":
  req(set(node)=={"kind","value"} and type(node["value"]) in (int,float) and abs(node["value"])<=1000000 and math.isfinite(node["value"]),"EXPRESSION_CONSTANT")
 elif kind=="binary":
  req(set(node)=={"kind","op","left","right"} and node["op"] in ("add","sub","mul","div"),"EXPRESSION_OP")
  validate_expr(node["left"],depth+1,budget);validate_expr(node["right"],depth+1,budget)
 else:raise ValueError("EXPRESSION_KIND")
def validate(spec):
 req(isinstance(spec,dict) and set(spec)=={"name","label","period","expression"},"STUDY_SCHEMA")
 req(isinstance(spec["name"],str) and isinstance(spec["label"],str) and 1<=len(spec["label"].strip())<=60,"STUDY_LABEL")
 if spec["name"]=="CUSTOM":
  req(spec["period"] is None,"CUSTOM_PERIOD");validate_expr(spec["expression"])
 else:
  req(spec["expression"] is None and spec["name"] in CATALOG,"STUDY_NAME")
  leaf({"kind":"study","name":spec["name"],"period":spec["period"],"output":CATALOG[spec["name"]][2][0]})
 return spec
def compute(bars,spec,cache=None):
 validate(spec);cache={} if cache is None else cache
 req(0<len(bars)<=1200,"STUDY_BAR_BUDGET")
 c=[b["close"] for b in bars];h=[b["high"] for b in bars];l=[b["low"] for b in bars];v=[b["volume"] for b in bars]
 def calc(name,p):
  key=(name,p)
  if key in cache:return cache[key]
  if name=="SMA":out={"value":I.sma(c,p)}
  elif name=="EMA":out={"value":I.ema(c,p)}
  elif name=="RSI":out={"value":I.rsi_wilder(c,p)}
  elif name=="ATR":out={"value":I.atr_wilder(h,l,c,p)}
  elif name=="MACD":out=I.macd(c)
  elif name=="BOLLINGER":out=I.bollinger(c,p)
  elif name=="VOLUME_RATIO":out={"value":I.volume_ratio(v,p)}
  elif name=="CMF":out={"value":I.cmf(h,l,c,v,p)}
  elif name=="MA_WIDTH":out=I.ma_geometry(c)
  elif name=="PRICE_RANGE":out=I.price_geometry([b["open"] for b in bars],h,l,c,p)
  else:raise ValueError("STUDY_NAME")
  out={k:out[k] for k in CATALOG[name][2]};cache[key]=out;return out
 def expr(n):
  if n["kind"]=="study":return calc(n["name"],n["period"])[n["output"]]
  if n["kind"]=="constant":return [n["value"]]*len(c)
  a,b=expr(n["left"]),expr(n["right"]);op=n["op"];out=[]
  for x,y in zip(a,b):
   if x is None or y is None or (op=="div" and y==0):out.append(None);continue
   z=x+y if op=="add" else x-y if op=="sub" else x*y if op=="mul" else x/y
   out.append(z if math.isfinite(z) and abs(z)<=1e12 else None)
  return out
 name=spec["name"]
 if name=="CUSTOM":
  values={"value":expr(spec["expression"])};definition=VERSION+":CUSTOM";pane="panel"
 else:
  definition,pane,_,_=CATALOG[name];values=calc(name,spec["period"])
 req(all(len(a)==len(c) and all(x is None or (type(x) in (int,float) and math.isfinite(x)) for x in a) for a in values.values()),"STUDY_ALIGNMENT")
 return {"definition":definition,"library":I.LIBRARY_VERSION,"spec_hash":digest(spec),"pane":pane,"series":values}
def manifest():
 return {"schema":VERSION,"max_studies":MAX_STUDIES,"max_nodes":MAX_NODES,"catalog":[{"name":k,"definition":v[0],"pane":v[1],"outputs":list(v[2]),"period":v[3]} for k,v in CATALOG.items()]}
