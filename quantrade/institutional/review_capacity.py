"""Candidate review scheduling over the existing institutional audit chain.
Fixture enrollment never constitutes an actual independent reviewer registry.
"""
from .ic_reference import req,token,clock,sha
from zoneinfo import ZoneInfo
import re
SCHEMA="""CREATE TABLE IF NOT EXISTS ic_review_reference_slots(
 slot TEXT PRIMARY KEY,reviewer TEXT NOT NULL,month TEXT NOT NULL,scope TEXT NOT NULL,
 level INTEGER NOT NULL,expires TEXT NOT NULL,authority_ref TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ic_review_reference_assignments(
 slot TEXT PRIMARY KEY REFERENCES ic_review_reference_slots(slot),case_id TEXT NOT NULL,
 version_sha TEXT NOT NULL,author TEXT NOT NULL,assigned_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ic_review_reference_results(
 slot TEXT PRIMARY KEY REFERENCES ic_review_reference_assignments(slot),
 evidence_sha TEXT NOT NULL,result TEXT NOT NULL,at TEXT NOT NULL,expires TEXT NOT NULL);
"""
def digest(v):req(isinstance(v,str) and re.fullmatch(r"[a-f0-9]{64}",v),"DIGEST");return v
class ReviewCapacity:
    def __init__(self,kernel,*,initialize=True):
        self.k=kernel;self.db=kernel.conn
        if initialize:self.db.executescript(SCHEMA)
    def register(self,*,slot,reviewer,scope,level,month,expires,authority_ref,environment):
        req(environment=="SCENARIO","REAL_REVIEWER_AUTHORITY_NOT_CONNECTED")
        for x in (slot,reviewer,scope,authority_ref):token(x)
        req(type(level) is int and level in (2,3) and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])",month),"LEVEL_OR_MONTH")
        exp=clock(expires);req(exp.astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m")==month,"SLOT_MONTH")
        with self.db:
            self.db.execute("INSERT INTO ic_review_reference_slots VALUES(?,?,?,?,?,?,?)",(slot,reviewer,month,scope,level,exp.isoformat(),authority_ref))
            self.k._ledger("ICReviewReference",slot,"FIXTURE_SLOT_REGISTERED",{"scope":scope,"month":month,"level":level})
    def allocate(self,*,case_id,version_sha,author,scope,level,now,environment):
        out={"state":"BLOCKED","reason":"REVIEW_UNAVAILABLE","independent_review_verified":False,"order_authorized":False}
        if environment!="SCENARIO":return out
        for x in (case_id,author,scope):token(x)
        digest(version_sha);req(type(level) is int and level in (2,3),"LEVEL")
        need=1 if level==2 else 2
        at=clock(now);month=at.astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m")
        self.db.execute("BEGIN IMMEDIATE")
        try:
            existing=self.db.execute("""SELECT s.*,a.author,a.assigned_at FROM ic_review_reference_assignments a JOIN ic_review_reference_slots s USING(slot)
                WHERE a.case_id=? AND a.version_sha=? ORDER BY s.slot""",(case_id,version_sha)).fetchall()
            if existing:
                req(all(x["author"]==author and x["scope"]==scope and x["level"]>=level and x["month"]==month and clock(x["expires"])>at for x in existing),"EXISTING_ASSIGNMENT_SCOPE_OR_EXPIRY")
                chosen=existing
            else:
                rows=self.db.execute("""SELECT s.* FROM ic_review_reference_slots s LEFT JOIN ic_review_reference_assignments a USING(slot)
                   WHERE a.slot IS NULL AND s.month=? AND s.scope=? AND s.level>=? AND s.reviewer!=? AND s.expires>? ORDER BY s.slot""",(month,scope,level,author,at.isoformat())).fetchall()
                chosen=[];seen=set()
                for x in rows:
                    if x["reviewer"] not in seen:chosen.append(x);seen.add(x["reviewer"])
                    if len(chosen)==need:break
                if len(chosen)<need:self.db.commit();return out
                for x in chosen:
                    self.db.execute("INSERT INTO ic_review_reference_assignments VALUES(?,?,?,?,?)",(x["slot"],case_id,version_sha,author,at.isoformat()))
                    self.k._ledger("ICReviewReference",x["slot"],"FIXTURE_REVIEW_ASSIGNED",{"case_id":case_id,"version_sha":version_sha})
            req(len({x["reviewer"] for x in chosen})>=need,"REVIEW_CAPACITY")
            self.db.commit()
            return {**out,"state":"SCENARIO_ASSIGNED","reason":None,"slots":[x["slot"] for x in chosen]}
        except BaseException:self.db.rollback();raise
    def result(self,slot,*,reviewer,version_sha,evidence_sha,original_access_ref,result,now,expires):
        for x in (slot,reviewer,original_access_ref):token(x)
        digest(version_sha);digest(evidence_sha);at=clock(now);end=clock(expires)
        req(result in ("PASS","DISSENT","BLOCKED"),"RESULT")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row=self.db.execute("SELECT s.*,a.version_sha,a.author,a.assigned_at FROM ic_review_reference_slots s JOIN ic_review_reference_assignments a USING(slot) WHERE slot=?",(slot,)).fetchone()
            req(row is not None and row["reviewer"]==reviewer!=row["author"] and row["version_sha"]==version_sha,"REVIEW_IDENTITY_OR_VERSION")
            req(clock(row["assigned_at"])<=at<end<=clock(row["expires"]),"REVIEW_EXPIRY")
            self.db.execute("INSERT INTO ic_review_reference_results VALUES(?,?,?,?,?)",(slot,evidence_sha,result,at.isoformat(),end.isoformat()))
            self.k._ledger("ICReviewReference",slot,"FIXTURE_REVIEW_RESULT",{"result":result,"evidence_sha":evidence_sha,"original_access_ref":original_access_ref,"version_sha":version_sha})
    def check(self,*,case_id,version_sha,level,now,environment,scope=None):
        out={"state":"BLOCKED","reason":"REVIEW_UNAVAILABLE","independent_review_verified":False,"order_authorized":False}
        if environment!="SCENARIO":return out
        req(type(level) is int and level in (2,3),"LEVEL");at=clock(now)
        rows=self.db.execute("""SELECT s.reviewer,s.level,s.scope,a.author,r.result,r.at,r.expires FROM ic_review_reference_assignments a
             JOIN ic_review_reference_slots s USING(slot) LEFT JOIN ic_review_reference_results r USING(slot)
             WHERE a.case_id=? AND a.version_sha=?""",(case_id,digest(version_sha))).fetchall()
        valid=[x for x in rows if (scope is None or x["scope"]==scope) and x["reviewer"]!=x["author"] and x["at"] and clock(x["at"])<=at<clock(x["expires"]) and x["level"]>=level]
        if any(x["result"]!="PASS" for x in valid):return {**out,"reason":"DISSENT_OR_BLOCK"}
        if len({x["reviewer"] for x in valid})<(1 if level==2 else 2):return out
        return {**out,"state":"SCENARIO_REVIEW_COVERAGE","reason":"NO_ACTUAL_INDEPENDENT_AUTHORITY"}
