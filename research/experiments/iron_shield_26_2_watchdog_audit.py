"""IRON SHIELD 26-2 read-only research candidate; not imported by runtime.
Caller supplies the existing watchdog SQLite connection and UTC timestamp.
No network, write, approval, retry, cancellation, or actual delivery assertion.
"""
import json
import hashlib
from datetime import datetime, timezone

def stamp(x):
    d=datetime.fromisoformat(x)
    if d.utcoffset() is None: raise ValueError("NAIVE_TIMESTAMP")
    return d.astimezone(timezone.utc)

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def audit_pending(db,now):
    findings=[]; current=stamp(now)
    for ident,at,body,state,n in db.execute('SELECT id,at,body,state,attempts FROM monitor_reference_alerts'):
        try:
            payload=json.loads(body)
            if digest(payload)!=ident: raise ValueError('DIGEST')
            rows=db.execute('SELECT n,at,state,receipt_sha FROM monitor_reference_attempts WHERE id=? ORDER BY n',(ident,)).fetchall()
            if [r[0] for r in rows]!=list(range(1,n+1)) or not 0<=n<=3: raise ValueError('ATTEMPT_SEQUENCE')
            if state not in ('READY','DELIVERY_UNKNOWN','FIXTURE_RECEIVED'): raise ValueError('STATE')
            if (state=='READY' and n!=0) or (state!='READY' and (not rows or rows[-1][2]!=state)): raise ValueError('STATE_BINDING')
            if any(r[2] not in ('DELIVERY_UNKNOWN','FIXTURE_RECEIVED') or (r[2]=='FIXTURE_RECEIVED')!=(r[3] is not None) for r in rows): raise ValueError('RECEIPT_STATE')
            age=(current-stamp(at)).total_seconds()
            if age<0: raise ValueError('CLOCK')
            if state!='FIXTURE_RECEIVED':
                findings.append({'id':ident,'state':state,'age_s':age,'attempts':n,'escalation_required':n>=3 or age>=1800,'owner':'AUD/HQ','actual_delivery_verified':False})
        except (ValueError,TypeError,KeyError,ArithmeticError):
            findings.append({'id':ident,'state':'INTEGRITY_UNVERIFIED','escalation_required':True,'owner':'AUD','actual_delivery_verified':False})
    return findings
