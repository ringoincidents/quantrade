"""Synthetic POSIX privilege separation probe; run only in disposable container.
Never reads or copies actual holdout data. No deployment or research activation.
"""
import os,tempfile,stat
from pathlib import Path

RESEARCH=65534
EVALUATOR=65533
def run():
    if os.geteuid()!=0:raise RuntimeError("DISPOSABLE_ROOT_PROBE_REQUIRED")
    with tempfile.TemporaryDirectory(prefix="qt-fixture-") as name:
        root=Path(name);root.chmod(0o755)
        train=root/"train";train.mkdir();os.chown(train,0,RESEARCH);train.chmod(0o550)
        hold=root/"holdout";hold.mkdir();os.chown(hold,0,EVALUATOR);hold.chmod(0o550)
        files=[train/"training.csv",hold/"holdout.csv",hold/"criteria.json",hold/"evaluator.py"]
        for i,p in enumerate(files):
            p.write_text("SYNTHETIC-FIXTURE-"+str(i));os.chown(p,0,RESEARCH if i==0 else EVALUATOR);p.chmod(0o440)
        def denied(action):
            try:action()
            except PermissionError:return
            raise RuntimeError("UNEXPECTED_ACCESS")
        def child(uid,role):
            pid=os.fork()
            if pid==0:
                try:
                    os.setgroups([]);os.setgid(uid);os.setuid(uid)
                    assert os.geteuid()==uid and os.getgroups()==[]
                    caps=next(x for x in Path("/proc/self/status").read_text().splitlines() if x.startswith("CapEff:"))
                    assert int(caps.split()[1],16)==0
                    if role=="research":
                        assert files[0].read_text()=="SYNTHETIC-FIXTURE-0"
                        denied(lambda:list(hold.iterdir()))
                        for p in files[1:]:
                            denied(p.read_text);denied(lambda p=p:p.write_text("changed"))
                        denied(lambda:os.rename(hold,root/"renamed"))
                    else:
                        assert files[1].read_text()=="SYNTHETIC-FIXTURE-1"
                        assert files[2].read_text()=="SYNTHETIC-FIXTURE-2"
                        for p in files[1:]:denied(lambda p=p:p.write_text("changed"))
                        denied(lambda:(hold/"extra").touch())
                    os._exit(0)
                except BaseException:os._exit(1)
            _,status=os.waitpid(pid,0)
            if not os.WIFEXITED(status) or os.WEXITSTATUS(status)!=0:raise RuntimeError(role+"_ISOLATION_FAILED")
        child(RESEARCH,"research");child(EVALUATOR,"evaluator")
        for i,p in enumerate(files):
            assert p.read_text()=="SYNTHETIC-FIXTURE-"+str(i)
        print("POSIX_DISTINCT_UID_SYNTHETIC_HOLDOUT_AND_EVALUATOR_PROBE_PASS")
if __name__=="__main__":run()
