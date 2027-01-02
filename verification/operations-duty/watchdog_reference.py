"""Durable external-watchdog candidate queue using existing heartbeat diagnostic.

No external endpoint, no scheduler, no alert provider, no automatic recovery.
A receiver must promise idempotency for the stable alert ID before retry.
"""
import sqlite3,json
from datetime import datetime
import heartbeat_diagnostic as health
import duty as core
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_reference_checks(
 at TEXT PRIMARY KEY,body TEXT NOT NULL,digest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_reference_alerts(
 id TEXT PRIMARY KEY,at TEXT NOT NULL,body TEXT NOT NULL,state TEXT NOT NULL,attempts INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_reference_attempts(
 id TEXT NOT NULL,n INTEGER NOT NULL,at TEXT NOT NULL,state TEXT NOT NULL,receipt_sha TEXT,
 PRIMARY KEY(id,n));"""
def require(ok,code):
    if not ok:raise ValueError(code)
def init(db):db.executescript(SCHEMA)
def check(db,signals,now,*,environment):
    require(environment=="SCENARIO","ACTUAL_MONITOR_NOT_CONNECTED")
    at=health.stamp(now).isoformat()
    v=health.assess(signals,at)
    body={"at":at,"signals":v["signals"],"alert_required":v["alert_required"],
        "independent_domain_verified":False,"automatic_recovery":False}
    with db:
        db.execute("BEGIN IMMEDIATE")
        prior=db.execute("SELECT at,body,digest FROM monitor_reference_checks ORDER BY at DESC LIMIT 1").fetchone()
        if prior:
            prev=json.loads(prior[1]);require(core.digest(prev)==prior[2] and at>=prior[0],"MONITOR_HISTORY")
            if at==prior[0]:
                require(prev==body,"MONITOR_CONFLICT");return None
        db.execute("INSERT INTO monitor_reference_checks VALUES(?,?,?)",(at,core.canonical(body),core.digest(body)))
        if not v["alert_required"] or (prior and prev["signals"]==body["signals"]):return None
        ident=core.digest(body)
        db.execute("INSERT INTO monitor_reference_alerts VALUES(?,?,?,'READY',0)",(ident,at,core.canonical(body)))
        return ident
def dispatch_fixture(db,ident,now,sink,*,idempotent_receiver=False):
    """One bounded attempt, journal before effect; a thrown response is unknown."""
    at=health.stamp(now).isoformat()
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT at,body,state,attempts FROM monitor_reference_alerts WHERE id=?",(ident,)).fetchone()
        require(row and row[0]<=at,"ALERT_MISSING_OR_TIME")
        require(row[2] in ("READY","DELIVERY_UNKNOWN") and row[3]<3,"ATTEMPT_LIMIT")
        require(row[2]!="DELIVERY_UNKNOWN" or idempotent_receiver is True,"RETRY_NOT_SAFE")
        body=json.loads(row[1]);require(core.digest(body)==ident,"ALERT_INTEGRITY")
        n=row[3]+1
        db.execute("UPDATE monitor_reference_alerts SET state='DELIVERY_UNKNOWN',attempts=? WHERE id=?",(n,ident))
        db.execute("INSERT INTO monitor_reference_attempts VALUES(?,?,?,'DELIVERY_UNKNOWN',NULL)",(ident,n,at))
    try:
        receipt=sink(ident,body)
        require(isinstance(receipt,dict) and receipt=={"alert_id":ident,"state":"FIXTURE_DURABLY_RECEIVED"},"RECEIPT")
    except Exception:return {"state":"DELIVERY_UNKNOWN","delivery_verified":False}
    with db:
        db.execute("BEGIN IMMEDIATE")
        cur=db.execute("UPDATE monitor_reference_alerts SET state='FIXTURE_RECEIVED' WHERE id=? AND attempts=? AND state='DELIVERY_UNKNOWN'",(ident,n))
        require(cur.rowcount==1,"ATTEMPT_CHANGED")
        db.execute("UPDATE monitor_reference_attempts SET state='FIXTURE_RECEIVED',receipt_sha=? WHERE id=? AND n=?",(core.digest(receipt),ident,n))
    return {"state":"FIXTURE_RECEIVED","delivery_verified":False,"independent_domain_verified":False}
