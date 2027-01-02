"""Research admission validation only. No optimizer, holdout access or activation."""
import hashlib,json
from datetime import datetime
from pathlib import Path
def require(ok,code):
    if not ok:raise ValueError(code)
def sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def freeze(plan):
    mandatory={"question","hypothesis","universe","rights_ref","pit_ref","baseline","mechanism","metric","criteria","max_trials","max_seconds","max_derivatives","level","registered_at","evaluator_sha","holdout_ref","min_samples","max_complexity"}
    require(isinstance(plan,dict) and mandatory<=set(plan),"PLAN_INCOMPLETE")
    for k in mandatory-{"max_trials","max_seconds","max_derivatives","min_samples","max_complexity"}:
        require(isinstance(plan[k],str) and bool(plan[k].strip()),"PLAN_FIELD")
    require(plan["level"] in ("R0","R1","R2","R3"),"LEVEL")
    limit={"R0":1,"R1":3,"R2":5,"R3":10}[plan["level"]]
    for k in ("max_trials","max_seconds","min_samples","max_complexity"):
        require(type(plan[k]) is int and plan[k]>0,"PLAN_BOUND")
    require(type(plan["max_derivatives"]) is int and 0<=plan["max_derivatives"]<=limit,"DERIVATIVE_LIMIT")
    require(datetime.fromisoformat(plan["registered_at"]).utcoffset() is not None,"PLAN_TIME")
    return sha(plan)
def evaluate(plan,expected_sha,trials,manifest,*,sample_count,complexity,independent_verified=False):
    require(freeze(plan)==expected_sha,"PLAN_CHANGED")
    require(isinstance(trials,list) and len({r["id"] for r in trials})==len(trials),"DUPLICATE_TRIAL")
    for row in trials:
        require(row["state"] in ("FAILED","ABORTED","COMPLETED") and type(row["seconds"]) is int and row["seconds"]>=0,"TRIAL_SCHEMA")
    require(len(trials)<=plan["max_trials"] and sum(r["seconds"] for r in trials)<=plan["max_seconds"],"TRIAL_BUDGET")
    fields={"provider","model_version","prompt_sha","training_cutoff","data_as_of","tool_version"}
    require(isinstance(manifest,dict) and fields<=set(manifest),"MODEL_MANIFEST")
    if manifest["training_cutoff"]=="UNKNOWN":state="RETROSPECTIVE_CONTAMINATION_UNRESOLVED"
    elif sample_count<plan["min_samples"]:state="DEFERRED_UNDERPOWERED"
    elif complexity>plan["max_complexity"]:state="BLOCKED_COMPLEXITY"
    else:state="REVIEW_PENDING"
    # A boolean claim cannot prove independent acceptance or holdout isolation.
    return {"state":state,"attempted_trials":len(trials),"failed_trials":sum(r["state"]!="COMPLETED" for r in trials),
            "independent_review_claimed":independent_verified is True,"independent_review_verified":False,
            "holdout_isolation_verified":False,"unattended_authorized":False,"adopted":False,"trade_authorized":False}
