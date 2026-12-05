"""Read-only source backup and offline replay rehearsal. Never switches a service.
Run as the dedicated account; production invocation requires the actual LUKS gate.
"""
import hashlib,importlib.util,json,os,sqlite3,stat
from pathlib import Path
from contextlib import closing
from engine import Store,canon
def require(v,err):
 if not v:raise ValueError(err)
def inspect(path):
 with closing(sqlite3.connect(Path(path).as_uri()+"?mode=ro",uri=True)) as d:
  d.execute("PRAGMA query_only=ON")
  require(d.execute("PRAGMA integrity_check").fetchall()==[("ok",)],"DB_INTEGRITY")
  tables={x[0] for x in d.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  require({"sessions","events"}<=tables and tables<={"sessions","events","chart_remote_nonces"},"DB_TABLE_SCOPE")
  h=hashlib.sha256();counts={}
  for t,order in [("sessions","id"),("events","session,rev"),("chart_remote_nonces","nonce")]:
   if t not in tables:continue
   counts[t]=0
   for row in d.execute("SELECT * FROM "+t+" ORDER BY "+order):
    h.update(canon([t,list(row)]).encode()+b"\n");counts[t]+=1
  require(counts["sessions"]<=20 and counts["events"]<=4000,"DB_BUDGET")
  require(not d.execute("SELECT 1 FROM events e LEFT JOIN sessions s ON e.session=s.id WHERE s.id IS NULL LIMIT 1").fetchone(),"ORPHAN_EVENT")
  ids=[r[0] for r in d.execute("SELECT id FROM sessions ORDER BY id")]
 return h.hexdigest(),counts,ids
def replay(path,engine,ids):
 # Do not call Store.__init__ on source (it opens read-write).
 store=object.__new__(engine.Store);store.path=str(path)
 result=hashlib.sha256()
 with closing(sqlite3.connect(Path(path).as_uri()+"?mode=ro",uri=True)) as d:
  d.execute("PRAGMA query_only=ON")
  for sid in ids:
   state,snaps=store._read(d,sid)
   result.update(canon([sid,state,snaps]).encode()+b"\n")
 return result.hexdigest()
def backup(source,target):
 with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as src:
  with closing(sqlite3.connect(target)) as dst:src.backup(dst)
 with open(target,"rb") as f:os.fsync(f.fileno())
def reserve(path):
 fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600);os.close(fd)
def rehearse(source,archive,target,legacy,gate):
 source,archive,target=map(Path,(source,archive,target))
 require(all(p.is_absolute() and p==p.resolve() for p in (source,archive,target)),"PATH")
 require(len({source,archive,target})==3 and source.is_file(),"PATH_DISTINCT")
 require(all(gate(p) for p in (source,archive,target)),"PRIVATE_STORAGE_GATE")
 require(not archive.exists() and not target.exists(),"TARGET_EXISTS")
 before=inspect(source)
 reserve(archive);backup(source,archive)
 require(inspect(archive)==before and inspect(source)==before,"SOURCE_CHANGED_OR_COPY_MISMATCH")
 reserve(target);backup(archive,target)
 require(inspect(target)==before,"RESTORE_MISMATCH")
 import engine as new
 prior=replay(archive,legacy,before[2]);after=replay(target,new,before[2])
 require(prior==after,"LEGACY_REPLAY_MISMATCH")
 require(inspect(source)==before,"SOURCE_CHANGED")
 fd=os.open(source.parent,os.O_RDONLY|os.O_DIRECTORY)
 try:os.fsync(fd)
 finally:os.close(fd)
 return {"state":"COPY_AND_REPLAY_PASS","sessions":before[1]["sessions"],"events":before[1]["events"],"logical_digest":before[0],"replay_digest":after,"service_switched":False,"offsite_backup_verified":False}
def load_legacy(path):
 spec=importlib.util.spec_from_file_location("qt_legacy_engine",path);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
if __name__=="__main__":
 import argparse
 from storage_layout import runtime_gate
 p=argparse.ArgumentParser();p.add_argument("--source",required=True);p.add_argument("--archive",required=True);p.add_argument("--target",required=True);p.add_argument("--legacy-engine",required=True);a=p.parse_args()
 paths=list(map(Path,(a.source,a.archive,a.target)))
 require(paths[0].name=="chart-lab-v03.sqlite" and paths[2].name=="chart-lab-v06.sqlite" and paths[1].name.startswith("chart-lab-v03-backup-") and paths[1].suffix==".sqlite","FILENAME_SCOPE")
 g=runtime_gate(os.environ,a.source);require(g is not None,"GATE")
 print(json.dumps(rehearse(*paths,load_legacy(a.legacy_engine),lambda x:g.check(x).get("private_access")),sort_keys=True))
