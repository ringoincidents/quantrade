"""Read-only elapsed evidence checker for the existing PUBLIC_REFERENCE pilot.
No activation, no test clock CLI, no release or F08 acceptance authority.
"""
import argparse
import json
import time
import operations_audit as audit

DURATIONS=(24,72,168)
MAX_GAP=1200
def evaluate(source,assurance,start,now):
    if type(start) is not int or start<=0 or start>now:raise ValueError("INVALID_ACTIVATION")
    meta=dict(source.execute("SELECT k,v FROM public_meta"))
    out=[]
    for hours in DURATIONS:
        end=start+hours*3600
        item={"hours":hours,"required_until":end,"state":"PENDING_ELAPSED","source_jobs":0,"audit_samples":0}
        if now<end:
            out.append(item);continue
        if not (meta.get("audit_activation",now+1)<=start and meta.get("coverage_start",now+1)<=start):
            item.update(state="BLOCKED",reason="ACTIVATION_NOT_COVERED");out.append(item);continue
        slots=list(audit.expected(start,end))
        item["source_jobs"]=len(slots)
        reason=None
        for sop,due in slots:
            row=source.execute("SELECT * FROM public_jobs WHERE sop=? AND due=?",(sop,due)).fetchone()
            if row is None or row["state"]!="COLLECTED" or row["finished"] is None or not due<=row["finished"]<=due+audit.GRACE:
                reason="SOURCE_SLOT_NOT_COMPLETED";break
            try:
                obj=audit.verified(row["payload"],row["digest"])
                if obj.get("trade_authorized") is not False or obj.get("decision_authorized") is not False:raise ValueError()
                if obj.get("archive",{}).get("state")!="ARCHIVE_VERIFIED":raise ValueError()
                stages={r["stage"]:r for r in source.execute("SELECT * FROM duty_handoffs WHERE sop=? AND due=?",(sop,due))}
                if set(stages)!=set(audit.OWNERS) or any(r["state"]!="COMPLETED" for r in stages.values()):raise ValueError()
                for r in stages.values():audit.verified(r["body"],r["digest"])
            except (ValueError,KeyError,TypeError,AttributeError):
                reason="SOURCE_ARCHIVE_OR_HANDOFF_INVALID";break
        records=assurance.execute("SELECT at,body,digest FROM audits WHERE at>=? AND at<=? ORDER BY at",(start,end)).fetchall()
        item["audit_samples"]=len(records)
        last=start
        for row in records:
            at=row[0]
            if at-last>MAX_GAP:reason=reason or "AUDIT_GAP"
            last=at
            try:
                obj=audit.verified(row[1],row[2])
                if obj.get("checked_at")!=at or obj.get("state")!="PASS" or obj.get("trade_authorized") is not False or obj.get("llm_calls")!=0:raise ValueError()
            except (ValueError,KeyError,TypeError):reason=reason or "AUDIT_EXCEPTION"
        if not records or end-last>MAX_GAP:reason=reason or "AUDIT_GAP"
        item.update(state="BLOCKED" if reason else "PUBLIC_PILOT_EVIDENCE_COMPLETE",reason=reason)
        out.append(item)
    return {"schema":"QT_ELAPSED_EVIDENCE_V1","start":start,"checked_at":now,"windows":out,
            "scope":"PUBLIC_REFERENCE_ARCHIVE_PILOT_ONLY","independent_review":False,
            "f08_10_sessions":"NOT_EVALUATED","release_accepted":False,"order_authorized":False}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source-db",required=True);p.add_argument("--audit-db",required=True)
    p.add_argument("--approved-start-epoch",required=True,type=int)
    a=p.parse_args()
    src=audit.open_readonly(a.source_db);assurance=audit.open_readonly(a.audit_db)
    try:
        src.execute("BEGIN");assurance.execute("BEGIN")
        print(json.dumps(evaluate(src,assurance,a.approved_start_epoch,int(time.time())),sort_keys=True))
    finally:src.close();assurance.close()
if __name__=="__main__":main()
