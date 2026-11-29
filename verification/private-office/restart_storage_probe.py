"""Synthetic mount persistence check. Runs in two separate containers."""
import argparse
from pathlib import Path
from manual_portfolio import append,latest,backup
from manual_journal import append as event,read
from storage_layout import validate

def main():
    ap=argparse.ArgumentParser();ap.add_argument("mode",choices=("write","read"));ap.add_argument("--root",required=True)
    args=ap.parse_args();root=Path(args.root)
    db=root/"personal"/"manual.sqlite";bls=root/"market"/"reference.sqlite"
    validate(db,bls)
    if args.mode=="write":
        if db.exists():raise ValueError("FRESH_FIXTURE_REQUIRED")
        append(db,{"as_of":"2026-01-01T00:00:00Z","cash":{"KRW":"1000","USD":"0"},"positions":[]})
        event(db,{"id":"fixture","kind":"DEPOSIT","at":"2026-01-02T00:00:00Z","currency":"KRW","symbol":None,"quantity":None,"price":None,"amount":"100","fee":None,"note":None})
        append(db,{"as_of":"2026-01-02T00:00:00Z","cash":{"KRW":"1100","USD":"0"},"positions":[]})
        print("SYNTHETIC_FIXTURE_WRITTEN")
    else:
        from manual_accounting import read as accounting
        r=accounting(db)
        if latest(db)["nav_krw"]!="1100" or read(db)["totals"]["KRW"]["external_flow"]!="100" or r["performance"]["investment_pnl"]!="0":raise ValueError("PERSISTENCE_MISMATCH")
        dest=root/"personal"/"backup.sqlite";backup(db,dest)
        if accounting(dest)!=r:raise ValueError("RESTORE_MISMATCH")
        print("CROSS_CONTAINER_PERSISTENCE_AND_BACKUP_PASS")
if __name__=="__main__":main()
