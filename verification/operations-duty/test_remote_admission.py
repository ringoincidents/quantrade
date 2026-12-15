"""Remote admission offline candidate: no command transport or execution.
Run through existing duty suite. No production credentials, network, shell or broker.
"""
import hashlib
import hmac
import json
import re
import sqlite3
import unittest
import tempfile
from pathlib import Path

FIELDS = {"schema","id","mission","work","authority","issuer","approver",
          "kind","params","release_sha","artifact_sha","issued_at","expires_at","target"}
ID = r"[A-Za-z0-9_-]{1,80}"
HEX = r"[0-9a-f]{64}"

def require(ok, code):
    if not ok:
        raise ValueError(code)

def matches(v, pattern):
    return isinstance(v, str) and re.fullmatch(pattern, v) is not None

def canonical(v):
    return json.dumps(v, sort_keys=True, separators=(",",":"), allow_nan=False).encode("ascii")

def decode(raw):
    require(isinstance(raw,bytes) and 0 < len(raw) <= 8192,"SIZE")
    def unique(pairs):
        out = {}
        for k,v in pairs:
            require(k not in out,"DUPLICATE_FIELD")
            out[k] = v
        return out
    v = json.loads(raw, object_pairs_hook=unique)
    require(canonical(v) == raw,"CANONICAL")
    return v

class Gate:
    """Candidate isolated receipt projection; not canonical authority.
    Production role-specific asymmetric verifier and authoritative approval
    adapter are deliberately absent. No execution or automatic retry.
    """
    def __init__(self, db, *, target, release, artifact, verifier, authority):
        self.db, self.target, self.release, self.artifact = db,target,release,artifact
        self.verifier,self.authority = verifier,authority
        db.execute("PRAGMA synchronous=FULL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS remote_control(id INTEGER PRIMARY KEY CHECK(id=1),halted INTEGER NOT NULL CHECK(halted IN (0,1)));
        INSERT OR IGNORE INTO remote_control VALUES(1,1);
        CREATE TABLE IF NOT EXISTS remote_receipts(
        id TEXT PRIMARY KEY, authority TEXT UNIQUE NOT NULL, work TEXT UNIQUE NOT NULL,
        digest TEXT NOT NULL, state TEXT NOT NULL, reserved_at INTEGER NOT NULL, evidence TEXT);
        """)
    def halt(self):
        with self.db:
            self.db.execute("UPDATE remote_control SET halted=1 WHERE id=1")
    def recover(self):
        with self.db:
            self.db.execute("UPDATE remote_receipts SET state='INTERRUPTED_UNKNOWN' WHERE state='RESERVED'")
            self.db.execute("UPDATE remote_control SET halted=1 WHERE id=1")
    def reserve(self, raw, now):
        v = decode(raw)
        require(isinstance(v,dict) and set(v)=={"payload","issuer_sig","approval_sig"},"ENVELOPE")
        p = v["payload"]
        require(isinstance(p,dict) and set(p)==FIELDS and p["schema"]=="QT_REMOTE_ADMISSION_V1","FIELDS")
        for k in ("id","mission","work","authority","issuer","approver","target"):
            require(matches(p[k],ID),"IDENTITY")
        require(p["target"]==self.target and p["issuer"]!=p["approver"],"SCOPE")
        require(matches(self.release,r"[0-9a-f]{40}") and matches(self.artifact,HEX)
                and p["release_sha"]==self.release and p["artifact_sha"]==self.artifact,"RELEASE")
        i,e = p["issued_at"],p["expires_at"]
        require(type(now) is int and type(i) is int and type(e) is int and i<=now<e and 0<e-i<=300,"TTL")
        params = p["params"]
        require(isinstance(params,dict),"PARAMS")
        if p["kind"]=="HEALTH_FIXTURE":
            require(not params,"PARAMS")
        elif p["kind"]=="SEC_EDGAR_ONCE":
            require(set(params)=={"cik","accession"} and matches(params["cik"],r"[0-9]{10}")
                    and matches(params["accession"],r"[0-9]{10}-[0-9]{2}-[0-9]{6}"),"PARAMS")
        else:
            raise ValueError("KIND")
        body = canonical(p)
        for role,who,key in (("ISSUER",p["issuer"],"issuer_sig"),("APPROVER",p["approver"],"approval_sig")):
            sig=v[key]
            require(matches(sig,r"[A-Za-z0-9+/=_-]{16,512}") and self.verifier(role,who,body,sig) is True,"SIGNATURE")
        digest=hashlib.sha256(body).hexdigest()
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            require(self.db.execute("SELECT halted FROM remote_control WHERE id=1").fetchone()==(0,),"HALTED")
            require(self.authority(p,digest,now) is True,"AUTHORITY")
            try:
                self.db.execute("INSERT INTO remote_receipts VALUES(?,?,?,?,?,?,NULL)",
                    (p["id"],p["authority"],p["work"],digest,"RESERVED",now))
            except sqlite3.IntegrityError:
                raise ValueError("REPLAY") from None
        return digest
    def record(self, ident, evidence, success):
        require(matches(ident,ID) and matches(evidence,HEX) and type(success) is bool,"EVIDENCE")
        with self.db:
            n=self.db.execute("UPDATE remote_receipts SET state=?,evidence=? WHERE id=? AND state='RESERVED'",
                    ("REPORTED_UNREVIEWED" if success else "FAILED",evidence,ident)).rowcount
            require(n==1,"STATE")

class TestRemoteAdmission(unittest.TestCase):
    # Fixture HMAC is ONLY a test double. No production key or signing endpoint.
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"fixture.sqlite"
        self.db=sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.keys={("ISSUER","secretary"):b"synthetic-issuer",("APPROVER","founder"):b"synthetic-approver"}
        self.allowed=True
        self.gate=self.make(self.db)
        self.p=dict(schema="QT_REMOTE_ADMISSION_V1",id="cmd1",mission="m1",work="w1",authority="a1",
            issuer="secretary",approver="founder",kind="HEALTH_FIXTURE",params={},release_sha="a"*40,
            artifact_sha="b"*64,issued_at=100,expires_at=200,target="verification")
    def make(self,db):
        def verify(role,who,body,sig):
            key=self.keys.get((role,who))
            return key is not None and hmac.compare_digest(hmac.new(key,body,hashlib.sha256).hexdigest(),sig)
        return Gate(db,target="verification",release="a"*40,artifact="b"*64,
            verifier=verify,authority=lambda p,d,n:self.allowed)
    def envelope(self, **updates):
        p={**self.p,**updates}
        body=canonical(p)
        return canonical(dict(payload=p,issuer_sig=hmac.new(self.keys[("ISSUER","secretary")],body,hashlib.sha256).hexdigest(),
            approval_sig=hmac.new(self.keys[("APPROVER","founder")],body,hashlib.sha256).hexdigest()))
    def arm_fixture(self):
        # Test-only direct DB change. No production unhalt API exists.
        with self.db:
            self.db.execute("UPDATE remote_control SET halted=0")
    def test_default_halt(self):
        with self.assertRaisesRegex(ValueError,"HALTED"):self.gate.reserve(self.envelope(),150)
    def test_reserve_and_replay(self):
        self.arm_fixture()
        d=self.gate.reserve(self.envelope(),150)
        self.assertEqual(len(d),64)
        for update in ({},{"id":"cmd2","work":"w2"},{"id":"cmd3","authority":"a3"}):
            with self.assertRaisesRegex(ValueError,"REPLAY"):self.gate.reserve(self.envelope(**update),150)
        self.gate.record("cmd1","c"*64,True)
        self.assertEqual(self.db.execute("SELECT state FROM remote_receipts").fetchone()[0],"REPORTED_UNREVIEWED")
    def test_bad_inputs(self):
        self.arm_fixture()
        for updates in (dict(kind="SHELL"),dict(params={"command":"id"}),dict(expires_at=150),
                        dict(artifact_sha="c"*64),dict(target="production"),dict(approver="secretary"),
                        dict(issued_at=True),dict(kind="SEC_EDGAR_ONCE",params={"cik":"x","accession":"x"})):
            with self.subTest(updates=updates),self.assertRaises(ValueError):
                self.gate.reserve(self.envelope(**updates),150)
        self.assertEqual(self.db.execute("SELECT count(*) FROM remote_receipts").fetchone()[0],0)
    def test_forgery_and_revocation(self):
        self.arm_fixture()
        v=json.loads(self.envelope());v["approval_sig"]="0"*64
        with self.assertRaisesRegex(ValueError,"SIGNATURE"):self.gate.reserve(canonical(v),150)
        self.allowed=False
        with self.assertRaisesRegex(ValueError,"AUTHORITY"):self.gate.reserve(self.envelope(),150)
    def test_recovery_no_retry(self):
        self.arm_fixture();self.gate.reserve(self.envelope(),150)
        with sqlite3.connect(self.path) as db:
            gate=self.make(db);gate.recover()
            self.assertEqual(db.execute("SELECT state FROM remote_receipts").fetchone()[0],"INTERRUPTED_UNKNOWN")
            with self.assertRaisesRegex(ValueError,"HALTED"):gate.reserve(self.envelope(),150)
        self.arm_fixture()
        with self.assertRaisesRegex(ValueError,"REPLAY"):self.gate.reserve(self.envelope(),150)
    def test_halt(self):
        self.arm_fixture();self.gate.halt()
        with self.assertRaisesRegex(ValueError,"HALTED"):self.gate.reserve(self.envelope(),150)
    def test_sec_shape_only(self):
        self.arm_fixture()
        d=self.gate.reserve(self.envelope(kind="SEC_EDGAR_ONCE",params={"cik":"0000320193","accession":"0000320193-26-000001"}),150)
        self.assertEqual(len(d),64)
    def test_duplicate_json(self):
        with self.assertRaisesRegex(ValueError,"DUPLICATE_FIELD"):decode(b'{"a":1,"a":2}')
