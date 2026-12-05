import unittest,tempfile,copy
from engine import Store,fixture,snapshot
from indicators import ema,rsi_wilder,ma_geometry
from study_catalog import compute,validate,manifest
def spec(name,period=None,expression=None):return {"name":name,"label":name,"period":period,"expression":expression}
def leaf(name,p,out="value"):return {"kind":"study","name":name,"period":p,"output":out}
class StudyTests(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.store=Store(t.name+"/db");self.sid=self.store.create();self.d=self.store.read(self.sid)
 def cmd(self,op,args,actor="founder_fixture"):
  d=self.d;self.d=self.store.apply(self.sid,{"op":op,"args":args,"rev":d["state"]["revision"],"snapshot":d["snapshot"]["id"]},actor);return self.d
 def add(self,k,s):return self.cmd("study_add",{"id":k,"spec":s})
 def test_canonical_and_replay(self):
  self.add("ema",spec("EMA",20));self.add("rsi",spec("RSI",14));self.add("width",spec("MA_WIDTH"))
  p=[b["close"] for b in self.d["snapshot"]["bars"]];v=self.d["studies"]
  self.assertEqual(v["ema"]["series"]["value"],ema(p,20));self.assertEqual(v["rsi"]["series"]["value"],rsi_wilder(p,14));self.assertEqual(v["width"]["series"]["width"],ma_geometry(p)["width"])
  self.assertEqual(self.store.read(self.sid),self.d);self.cmd("frame",{"frame":"W"});self.assertEqual(len(self.d["studies"]["rsi"]["series"]["value"]),len(self.d["snapshot"]["bars"]))
  self.cmd("study_remove",{"id":"rsi"});self.assertNotIn("rsi",self.d["studies"])
 def test_custom_causal_and_zero(self):
  e={"kind":"binary","op":"sub","left":leaf("EMA",5),"right":leaf("SMA",20)}
  self.add("c",spec("CUSTOM",expression=e));s=self.d["snapshot"];x=self.d["studies"]["c"]["series"]["value"]
  short=compute(s["bars"][:200],spec("CUSTOM",expression=e))["series"]["value"];self.assertEqual(x[:200],short);self.assertEqual(x[:19],[None]*19)
  e["op"]="div";e["right"]={"kind":"constant","value":0};self.assertTrue(all(x is None for x in compute(s["bars"],spec("CUSTOM",expression=e))["series"]["value"]))
 def test_all_catalog(self):
  b=self.d["snapshot"]["bars"];m=manifest()
  for c in m["catalog"]:
   v=compute(b,spec(c["name"],c["period"]));self.assertEqual(set(v["series"]),set(c["outputs"]));self.assertEqual(v["definition"],c["definition"])
 def test_bounds_and_permissions(self):
  for i in range(8):self.add(str(i),spec("EMA",i+1))
  with self.assertRaisesRegex(ValueError,"STUDY_LIMIT"):self.add("nine",spec("RSI",14))
  with self.assertRaisesRegex(ValueError,"AI_SCOPE"):self.cmd("study_remove",{"id":"0"},"mock_ai")
  for v in [spec("SMA",401),spec("CUSTOM",expression={"kind":"eval","code":"1"}),spec("CUSTOM",expression={"kind":"constant","value":float("inf")})]:
   with self.assertRaises(ValueError):validate(v)
  n=leaf("EMA",5)
  for _ in range(6):n={"kind":"binary","op":"add","left":n,"right":leaf("EMA",5)}
  with self.assertRaisesRegex(ValueError,"BUDGET"):validate(spec("CUSTOM",expression=n))

 def test_precommit_resource_guard(self):
  from unittest.mock import patch
  original=self.d
  with patch("engine.MAX_PROJECT_BYTES",100):
   with self.assertRaisesRegex(ValueError,"RESPONSE_RESOURCE_LIMIT"):self.add("ema",spec("EMA",20))
  self.assertEqual(self.store.read(self.sid),original)
  with patch("engine.MAX_SMA_PERIODS",4):
   with self.assertRaisesRegex(ValueError,"SMA_RESOURCE_LIMIT"):self.cmd("indicator",{"period":120,"add":True})
  self.assertEqual(self.store.read(self.sid),original)
