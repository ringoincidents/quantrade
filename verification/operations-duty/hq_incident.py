"""Read-only HQ incident projection over existing three ledgers.
No report body, raw exception, credentials, POST, automatic closure or repair.
"""
import argparse,json,re,sqlite3
from pathlib import Path
import operations_audit as audit
import hq_bridge as hq
def table(db,name):return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None
def hex_or_none(v):return v if isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v) else None
def integer(v):return v if type(v) is int and v>=0 else None
def inspect(source,audits,outbox):
    result={"state":"REVIEW_REQUIRED","public_unknown":[],"audit_unknown":[],"latest_audit":None,
            "transport_reconciled":[],"holdings_acceptance_verified":False,"defect_closed":False,
            "trade_authorized":False}
    if table(source,"hq_outbox"):
        result["public_unknown_count"]=source.execute("SELECT count(*) FROM hq_outbox WHERE state='DELIVERY_UNKNOWN'").fetchone()[0]
        for row in source.execute("SELECT digest,hour,attempted FROM hq_outbox WHERE state='DELIVERY_UNKNOWN' ORDER BY hour LIMIT 30"):
            result["public_unknown"].append({"digest":hex_or_none(row[0]),"hour":integer(row[1]),"attempted":integer(row[2])})
    else:result["public_unknown_count"]=None
    if table(outbox,"audit_hq_outbox"):
        result["audit_unknown_count"]=outbox.execute("SELECT count(*) FROM audit_hq_outbox WHERE state='DELIVERY_UNKNOWN'").fetchone()[0]
        for row in outbox.execute("SELECT at,body FROM audit_hq_outbox WHERE state='DELIVERY_UNKNOWN' ORDER BY at LIMIT 30"):
            sha=None
            try:
                prefix="QT-HQ-AUDIT-V1 "
                if row[1].startswith(prefix):
                    obj=json.loads(row[1][len(prefix):]);sha=hex_or_none(obj["digest"])
                    if audit.digest(obj["status"])!=sha:sha=None
            except (ValueError,TypeError,KeyError):pass
            result["audit_unknown"].append({"at":integer(row[0]),"digest":sha})
    else:result["audit_unknown_count"]=None
    if table(audits,"audits"):
        row=audits.execute("SELECT at,body,digest FROM audits ORDER BY at DESC LIMIT 1").fetchone()
        if row:
            p=audit.verified(row[1],row[2])
            if p["checked_at"]!=row[0] or p["state"] not in ("PASS","EXCEPTION"):raise ValueError("AUDIT_INTEGRITY")
            result["latest_audit"]={"at":integer(row[0]),"state":p["state"],"uncertain":integer(p["findings"].get("HQ_DELIVERY_UNCERTAIN",0))}
    if table(source,"hq_recovery_receipts"):
        for row in source.execute("""SELECT r.digest,r.comment_id,r.checked_at,o.state,o.comment_id
           FROM hq_recovery_receipts r JOIN hq_outbox o ON r.digest=o.digest ORDER BY checked_at DESC LIMIT 30"""):
            if row[3]=="SENT" and row[1]==row[4] and hex_or_none(row[0]):
                result["transport_reconciled"].append({"digest":row[0],"comment_id":integer(row[1]),"checked_at":integer(row[2]),
                      "state":"LOCAL_TRANSPORT_RECEIPT_RECORDED_NOT_HOLDINGS_ACCEPTANCE"})
    return result
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source-db",required=True);p.add_argument("--audit-db",required=True);p.add_argument("--audit-outbox",required=True)
    a=p.parse_args();connections=[]
    try:
        for path in (a.source_db,a.audit_db,a.audit_outbox):
            db=audit.open_readonly(path);connections.append(db);db.execute("BEGIN")
        print(audit.canon(inspect(*connections)))
    finally:
        for db in connections:db.close()
if __name__=="__main__":main()
