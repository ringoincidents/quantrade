import json
import sqlite3
from quantrade.institutional.daily_analysis_coverage import audit_daily_case, SLOTS

NOW="2026-12-05T03:00:00+00:00"
SESSION="2026-12-04"

def setup():
    db=sqlite3.connect(":memory:")
    db.execute("CREATE TABLE evidence(evidence_id TEXT,case_id TEXT,source TEXT,observed_at TEXT,fact TEXT,provenance TEXT,created_at TEXT)")
    return db

def add(db,scope,subject,slot,*,eid=None,case="C",value=0,expiry="2026-12-06T00:00:00+00:00",session=SESSION,available="2026-12-05T01:00:00+00:00",environment="SCENARIO"):
    db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",(
      eid or ":".join((scope,subject,slot)),case,"fixture","2026-12-05T00:00:00+00:00",
      json.dumps({"value":value}),json.dumps({"daily_coverage":{"scope":scope,"subject":subject,"slot":slot,"review_session":session,"available_at":available,"expires_at":expiry,"method_version":"fixture-v1","environment":environment}}),"2026-12-05T02:00:00+00:00"))

def audit(db,issuers=None):
    return audit_daily_case(db,"C",market_sessions={"KRX":SESSION},issuers={"A":"KRX"} if issuers is None else issuers,portfolio_session=SESSION,as_of=NOW)

def fill(db):
    for scope,subject in (("MARKET","KRX"),("ISSUER","A"),("PORTFOLIO","PORTFOLIO")):
        for slot in SLOTS[scope]:add(db,scope,subject,slot)

def test_empty_is_not_complete():
    r=audit(setup())
    assert r["status"]=="INCOMPLETE"
    assert r["required"]==58 and r["declared_current"]==0

def test_complete_fixture_does_not_authorize():
    db=setup();fill(db);r=audit(db)
    assert r["status"]=="DECLARED_COVERAGE_COMPLETE"
    assert r==audit(db)
    for k in ("order_authorized","analysis_quality_verified","source_authenticity_verified","independent_review_verified","scope_completeness_verified","policy_activated"):
        assert r[k] is False

def test_duplicate_cross_case():
    db=setup();fill(db)
    add(db,"ISSUER","A","quote",eid="duplicate")
    add(db,"ISSUER","A","cash_flow",eid="other",case="OTHER")
    r=audit(db)
    assert r["status"]=="INCOMPLETE"
    assert [c["slot"] for c in r["cells"] if c["status"]=="CONFLICT"]==["quote"]

def test_stale_future_unknown_environment():
    db=setup()
    add(db,"ISSUER","A","quote",expiry=NOW)
    add(db,"ISSUER","A","cash_flow",available="2026-12-07T00:00:00+00:00")
    add(db,"ISSUER","A","valuation_range",value="UNKNOWN")
    add(db,"ISSUER","A","chart_monthly",environment="LIVE")
    add(db,"ISSUER","A","chart_daily",session="2026-12-03")
    s={c["slot"]:c["status"] for c in audit(db)["cells"] if c["subject"]=="A"}
    assert s["quote"]==s["chart_daily"]=="STALE"
    assert s["cash_flow"]==s["valuation_range"]==s["chart_monthly"]=="INVALID"

def test_wrong_scope_malformed():
    db=setup();fill(db)
    add(db,"ISSUER","WRONG","quote",eid="wrong")
    db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",("bad","C","fixture",NOW,"{}","{",NOW))
    r=audit(db)
    assert r["status"]=="INCOMPLETE"
    assert r["malformed_evidence_ids"]==["bad","wrong"]

def test_second_issuer_omission():
    db=setup();fill(db)
    r=audit(db,{"A":"KRX","B":"KRX"})
    assert r["status"]=="INCOMPLETE"
    assert sum(c["subject"]=="B" and c["status"]=="MISSING" for c in r["cells"])==26

def test_hash_changes_on_fact_change():
    db=setup();fill(db);before=audit(db)["report_sha256"]
    db.execute("UPDATE evidence SET fact=? WHERE evidence_id=?",('{"value":1}',"ISSUER:A:quote"))
    assert audit(db)["report_sha256"]!=before
