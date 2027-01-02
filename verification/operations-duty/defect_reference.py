"""Candidate audit defect history; no production authority or automatic closure."""
import re,json
from datetime import datetime
import duty as core
SCHEMA="""CREATE TABLE IF NOT EXISTS audit_defect_reference(
 id TEXT PRIMARY KEY,fingerprint TEXT NOT NULL,severity TEXT NOT NULL,scope TEXT NOT NULL,
 owner TEXT NOT NULL,opened TEXT NOT NULL,state TEXT NOT NULL,prior_id TEXT);
CREATE TABLE IF NOT EXISTS audit_defect_events(
 seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT NOT NULL,event TEXT NOT NULL,
 at TEXT NOT NULL,body TEXT NOT NULL,digest TEXT NOT NULL);"""
def require(ok,code):
    if not ok:raise ValueError(code)
def stamp(s):
    x=datetime.fromisoformat(s);require(x.utcoffset() is not None,"TIME");return x
def token(s):require(isinstance(s,str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}",s),"ID");return s
def hashref(s):require(isinstance(s,str) and re.fullmatch(r"[0-9a-f]{64}",s),"EVIDENCE");return s
def init(db):db.executescript(SCHEMA)
def add(db,ident,event,at,data):
    row=db.execute("SELECT digest,at FROM audit_defect_events WHERE id=? ORDER BY seq DESC LIMIT 1",(ident,)).fetchone()
    if row:require(stamp(at)>=stamp(row[1]),"CLOCK_REGRESSION")
    body={"id":ident,"event":event,"at":at,"data":data,"previous":row[0] if row else None}
    db.execute("INSERT INTO audit_defect_events(id,event,at,body,digest) VALUES(?,?,?,?,?)",(ident,event,at,core.canonical(body),core.digest(body)))
def discover(db,*,ident,fingerprint,severity,scope,owner,at,evidence_sha,environment):
    require(environment=="SCENARIO","ACTUAL_AUTHORITY_NOT_CONNECTED")
    for x in (ident,fingerprint,scope,owner):token(x)
    hashref(evidence_sha);stamp(at);require(severity in ("A1","A2","A3","A4"),"SEVERITY")
    with db:
        db.execute("BEGIN IMMEDIATE")
        prior=db.execute("SELECT id,state,severity,scope,owner FROM audit_defect_reference WHERE fingerprint=? ORDER BY rowid DESC LIMIT 1",(fingerprint,)).fetchone()
        if prior and prior[1]!="CLOSED_SCENARIO":
            require(prior[2:]==(severity,scope,owner),"DEFECT_SCOPE_CHANGED")
            add(db,prior[0],"RECURRENCE",at,{"evidence_sha":evidence_sha})
            db.execute("UPDATE audit_defect_reference SET state=\x27OPEN\x27 WHERE id=?",(prior[0],));return prior[0]
        db.execute("INSERT INTO audit_defect_reference VALUES(?,?,?,?,?,?,'OPEN',?)",(ident,fingerprint,severity,scope,owner,at,prior[0] if prior else None))
        add(db,ident,"DISCOVERED",at,{"evidence_sha":evidence_sha,"prior_id":prior[0] if prior else None})
    return ident
def corrective(db,ident,*,owner,at,root_cause_sha,fix_sha,prevention_sha):
    for s in (root_cause_sha,fix_sha,prevention_sha):hashref(s)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT owner,state FROM audit_defect_reference WHERE id=?",(ident,)).fetchone()
        require(row and row[0]==owner and row[1]=="OPEN","OWNER_OR_STATE")
        add(db,ident,"CORRECTIVE_EVIDENCE",at,{"root_cause_sha":root_cause_sha,"fix_sha":fix_sha,"prevention_sha":prevention_sha})
        db.execute("UPDATE audit_defect_reference SET state='REVIEW_REQUIRED' WHERE id=?",(ident,))
def close_fixture(db,ident,*,reviewer,at,evidence_sha,scope,result,environment):
    require(environment=="SCENARIO" and result=="PASS","ACTUAL_AUTHORITY_NOT_CONNECTED")
    token(reviewer);hashref(evidence_sha)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT owner,state,severity,scope FROM audit_defect_reference WHERE id=?",(ident,)).fetchone()
        require(row and row[0]!=reviewer and row[1]=="REVIEW_REQUIRED" and row[3]==scope,"REVIEW_SCOPE_OR_IDENTITY")
        # Higher severity cannot close on a fixture reviewer label alone.
        require(row[2] in ("A1","A2"),"INDEPENDENT_AUTHORITY_REQUIRED")
        latest=db.execute("SELECT event FROM audit_defect_events WHERE id=? ORDER BY seq DESC LIMIT 1",(ident,)).fetchone()
        require(latest and latest[0]=="CORRECTIVE_EVIDENCE","RECURRENCE_REQUIRES_REMEDIATION")
        add(db,ident,"CLOSED_SCENARIO",at,{"reviewer":reviewer,"evidence_sha":evidence_sha})
        db.execute("UPDATE audit_defect_reference SET state='CLOSED_SCENARIO' WHERE id=?",(ident,))
    return {"state":"CLOSED_SCENARIO","independent_review_verified":False,"reactivation_authorized":False}
