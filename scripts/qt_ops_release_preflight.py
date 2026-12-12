"""Pure visibility-only preflight and mixed-state restore planner.
No filesystem mutation, host access, authorization, or secret output.
Input bytes must be separately collected and reviewed by an authorized operator.
"""
import hashlib
import re
import unittest
COMPONENTS=("sop-runner","status-publisher","chart-backend","office")
FLAGS={
    "sop-runner":("QT_SOP_EXECUTION_ENABLED","QT_RESEARCH_HANDOFF_REFERENCE_ENABLED","QT_DAILY_REFERENCE_V2_ENABLED"),
    "status-publisher":("QT_SOP_STATUS_V2_ENABLED","QT_SOP_REPORT_SUMMARY_ENABLED","QT_SOP_EXECUTION_ENABLED"),
    "chart-backend":("QT_SOP_STATUS_V2_ENABLED",),
    "office":("QT_SOP_STATUS_V2_ENABLED","QT_SOP_REPORT_SUMMARY_ENABLED","QT_SOP_EXECUTION_ENABLED","QT_DAILY_REFERENCE_V2_ENABLED"),
    "daily-pull":("QT_DAILY_REFERENCE_V2_ENABLED",),
    "daily-work":("QT_DAILY_REFERENCE_V2_ENABLED",),
    "worker":("QT_DART_SHARE_REFERENCE_ENABLED",),
}
SHA=re.compile(r"[0-9a-f]{40}")
def require(ok,code):
    if not ok:raise ValueError(code)
def preflight_flags(observed,*,activation=False,report=False,execution=False):
    require(type(activation) is bool and type(report) is bool and type(execution) is bool,"FLAG_MODE")
    require(activation or not(report or execution),"FLAG_DEPENDENCY")
    require(set(observed)==set(FLAGS),"FLAG_OWNER_SCOPE")
    wanted={owner:{flag:False for flag in names} for owner,names in FLAGS.items()}
    for owner in ("status-publisher","chart-backend","office"):
        wanted[owner]["QT_SOP_STATUS_V2_ENABLED"]=activation
    for owner in ("status-publisher","office"):
        wanted[owner]["QT_SOP_REPORT_SUMMARY_ENABLED"]=report
    for owner in ("sop-runner","status-publisher","office"):
        wanted[owner]["QT_SOP_EXECUTION_ENABLED"]=execution
    for owner,names in FLAGS.items():
        require(isinstance(observed[owner],dict) and set(observed[owner])==set(names),"FLAG_INVENTORY")
        require(all(type(v) is bool for v in observed[owner].values()),"FLAG_TYPE")
        require(observed[owner]==wanted[owner],"FLAG_MISMATCH")
    return {"flags_match":True,"deployment_authorized":False}
def digest(value):
    require(value is None or isinstance(value,bytes),"CONFIG_BYTES")
    return None if value is None else hashlib.sha256(value).hexdigest()
def plan(before,after,old_pins,new_pin):
    require(set(before)==set(after)==set(old_pins)==set(COMPONENTS),"COMPONENT_SCOPE")
    require(isinstance(new_pin,str) and SHA.fullmatch(new_pin),"PIN")
    out={}
    for name in COMPONENTS:
        require(isinstance(old_pins[name],str) and SHA.fullmatch(old_pins[name]) and old_pins[name]!=new_pin,"OLD_PIN")
        require(isinstance(before[name],dict) and isinstance(after[name],dict) and set(before[name])==set(after[name]) and bool(before[name]),"CONFIG_SCOPE")
        records={}
        for key in sorted(before[name]):
            require(isinstance(key,str) and re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}",key),"CONFIG_ID")
            a,z=before[name][key],after[name][key]
            records[key]={"before_sha256":digest(a),"after_sha256":digest(z),"before":a,"after":z}
        require(any(x["before"]!=x["after"] for x in records.values()),"NO_CHANGE")
        out[name]={"old_pin":old_pins[name],"new_pin":new_pin,"records":records}
    return out
def rollback(current,planned,applied):
    """Classify individual exact objects, including absent markers.
    Unknown content blocks the entire plan. Applied is operator-recorded order.
    """
    require(set(current)==set(planned)==set(COMPONENTS),"COMPONENT_SCOPE")
    require(isinstance(applied,list) and len(set(applied))==len(applied) and set(applied)<=set(COMPONENTS),"APPLIED_ORDER")
    restore={}
    for owner in COMPONENTS:
        rec=planned[owner]["records"]
        require(set(current[owner])==set(rec),"CONFIG_SCOPE")
        changes={}
        for key,row in rec.items():
            require(digest(row["before"])==row["before_sha256"] and digest(row["after"])==row["after_sha256"],"PLAN_INTEGRITY")
            live=current[owner][key]
            if live==row["before"]:continue
            require(live==row["after"] and owner in applied,"UNKNOWN_OR_UNRECORDED_CHANGE")
            changes[key]=row["before"]
        if changes:restore[owner]=changes
    return [(owner,restore[owner]) for owner in reversed(applied) if owner in restore]
class Tests(unittest.TestCase):
    def setUp(self):
        self.old={x:{"unit":b"old-"+x.encode(),"new-dropin":None} for x in COMPONENTS}
        self.new={x:{"unit":b"new-"+x.encode(),"new-dropin":b"flags=off"} for x in COMPONENTS}
        self.p=plan(self.old,self.new,{x:"a"*40 for x in COMPONENTS},"b"*40)
    def test_partial_and_absent(self):
        live={x:dict(self.old[x]) for x in COMPONENTS}
        live["sop-runner"]=dict(self.new["sop-runner"])
        live["status-publisher"]["new-dropin"]=b"flags=off"
        result=rollback(live,self.p,["sop-runner","status-publisher"])
        self.assertEqual(result,[("status-publisher",{"new-dropin":None}),("sop-runner",self.old["sop-runner"])])
        for owner,changes in result:live[owner].update(changes)
        self.assertEqual(live,self.old)
        self.assertEqual(rollback(live,self.p,[]),[])
    def test_unknown_and_unrecorded(self):
        live={x:dict(self.old[x]) for x in COMPONENTS}
        live["office"]["unit"]=b"unexpected"
        with self.assertRaises(ValueError):rollback(live,self.p,["office"])
        live["office"]=dict(self.new["office"])
        with self.assertRaises(ValueError):rollback(live,self.p,[])
    def test_flags(self):
        flags={x:{f:False for f in names} for x,names in FLAGS.items()}
        self.assertFalse(preflight_flags(flags)["deployment_authorized"])
        flags["office"]["QT_SOP_STATUS_V2_ENABLED"]=True
        with self.assertRaises(ValueError):preflight_flags(flags,activation=True)
        flags["chart-backend"]["QT_SOP_STATUS_V2_ENABLED"]=True
        flags["status-publisher"]["QT_SOP_STATUS_V2_ENABLED"]=True
        self.assertTrue(preflight_flags(flags,activation=True)["flags_match"])
        flags["worker"]["QT_DART_SHARE_REFERENCE_ENABLED"]=True
        with self.assertRaises(ValueError):preflight_flags(flags,activation=True)
if __name__=="__main__":unittest.main()
