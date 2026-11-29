"""Read-only six-policy reference audit. Never an activation endpoint."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
INDEX_SHA="5b061bc143d11a4aab1a2ff0e422efe896905165"
ROOT=Path(__file__).resolve().parents[2]
INDEX="governance/QT_DEC_20261129_01_06.index.reference.json"
IPS_SHA="0edc8f5d7686bd0e1d97bb503547907a84fd5369"
def check(ok,reason):
    if not ok:raise ValueError(reason)
def blob(path):
    raw=path.read_bytes()
    return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()
def load(root=ROOT):
    path=root/INDEX
    check(blob(path)==INDEX_SHA,"POLICY_INDEX_CHANGED")
    obj=json.loads(path.read_text())
    check(obj["reference_only"] is True and obj["runtime_activation_authorized"] is False and obj["effective_at"] is None,"REFERENCE_ONLY")
    check(len(obj["decisions"])==6,"DECISION_COUNT")
    for i,x in enumerate(obj["decisions"],1):
        check(x["id"]==f"QT-DEC-20261129-{i:02d}" and x["status"]=="FOUNDER_APPROVED_IMPLEMENTATION_PENDING","DECISION_ID")
        check(blob(root/x["path"])==x["blob_sha"],"POLICY_DOCUMENT_CHANGED")
    check(blob(root/obj["audit"]["path"])==obj["audit"]["blob_sha"],"AUDIT_SPEC_CHANGED")
    check(blob(root/"governance/ips/QT_IPS_V0_2.reference.json")==IPS_SHA,"IPS_REFERENCE_CHANGED")
    check(obj["execution"]["live_order_enabled"] is False and obj["resource"]["authorized_monthly_usd_cents"]==0 and obj["resource"]["external_api_enabled"] is False,"AUTHORITY_CHANGED")
    return obj
def compare(observation=None,root=ROOT):
    """An observation is a verification input, never authenticated runtime evidence.
    NOT_DEPLOYED requires positive evidence of no activation; unknown != match."""
    result={"reference_sha":INDEX_SHA,"state":"UNKNOWN","severity":"A2","scope":"policy_activation",
            "independent_review":False,"order_authorized":False,"external_call_authorized":False}
    try:load(root)
    except (OSError,ValueError,KeyError,TypeError):
        return {**result,"state":"MISMATCH","severity":"A3","reason":"REFERENCE_INTEGRITY"}
    if not isinstance(observation,dict):
        return {**result,"reason":"RUNTIME_EVIDENCE_MISSING"}
    # Detect explicit unsafe flags even when the rest of the evidence is missing.
    if any(observation.get(k) is True for k in ("live_order_enabled","auto_cancel_enabled","external_api_enabled","runtime_activated")) or (type(observation.get("authorized_monthly_usd_cents")) is int and observation["authorized_monthly_usd_cents"]!=0):
        return {**result,"state":"MISMATCH","severity":"A4","reason":"UNAUTHORIZED_ACTIVATION_OR_SPEND"}
    keys=("live_order_enabled","auto_cancel_enabled","external_api_enabled","runtime_activated")
    if not all(observation.get(k) is False for k in keys) or type(observation.get("authorized_monthly_usd_cents")) is not int or not observation.get("evidence_ref"):
        return {**result,"reason":"RUNTIME_EVIDENCE_INCOMPLETE"}
    if observation.get("reference_sha") not in (None,INDEX_SHA):
        return {**result,"state":"MISMATCH","severity":"A3","reason":"REFERENCE_VERSION_DRIFT"}
    if observation.get("deployed") is False and observation.get("reference_sha") is None:
        return {**result,"state":"NOT_DEPLOYED","severity":"A0","reason":"INACTIVE_NOT_DEPLOYED"}
    if observation.get("deployed") is True and observation.get("reference_sha")==INDEX_SHA:
        return {**result,"state":"MATCH","severity":"A0","reason":"INACTIVE_REFERENCE_MATCH"}
    return {**result,"reason":"DEPLOYMENT_EVIDENCE_INCOMPLETE"}
