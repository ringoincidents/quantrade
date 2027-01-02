"""Pure external-watchdog classification; does not deploy or send alerts."""
from datetime import datetime,timezone
def stamp(x):
    d=datetime.fromisoformat(x)
    if d.utcoffset() is None:raise ValueError("NAIVE_TIMESTAMP")
    return d.astimezone(timezone.utc)
def age_state(value,now):
    if value is None:return "UNKNOWN"
    try:age=(stamp(now)-stamp(value)).total_seconds()
    except (ValueError,TypeError):return "UNKNOWN"
    if age<0:return "UNKNOWN"
    return "NORMAL" if age<=600 else "DELAYED" if age<900 else "SUSPECT" if age<1800 else "CRITICAL"
def assess(signals,now,*,independent_domain=False):
    keys=("server","scheduler","monitor")
    states={k:age_state(signals.get(k),now) for k in keys}
    # Job/data freshness is deadline based; do not use heartbeat SLA for daily data.
    for k in ("job","data"):
        try:
            due=stamp(signals[k+"_due"]);last=stamp(signals[k+"_last"]);current=stamp(now)
            states[k]="UNKNOWN" if last>current else "NORMAL" if last>=due else "STALE" if current>=due else "PENDING"
        except (ValueError,TypeError,KeyError):states[k]="UNKNOWN"
    return {"signals":states,"alert_required":any(v not in ("NORMAL","PENDING") for v in states.values()),
            "independent_domain_verified":False,"independent_domain_claimed":independent_domain is True,
            "delivery_verified":False,"order_authorized":False,"automatic_recovery":False}
