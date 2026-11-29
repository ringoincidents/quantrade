"""Startup path separation and verification-host preflight; no provisioning."""
from pathlib import Path
from manual_portfolio import private_path
from portfolio_projection import require

def validate(manual_db=None,bls_db=None,treasury_dir=None):
    personal=private_path(manual_db) if manual_db else None
    market=[]
    if bls_db:market.append(private_path(bls_db))
    if treasury_dir:market.append(private_path(Path(treasury_dir)/"treasury_yields.sqlite"))
    if personal:
        for path in market:
            require(personal.parent!=path.parent and not personal.parent.is_relative_to(path.parent)
                    and not path.parent.is_relative_to(personal.parent),"PERSONAL_MARKET_DIRECTORY_OVERLAP")
    return {"state":"PATH_POLICY_PASS","private_enabled":bool(personal),"market_sources":len(market),
            "persistent_mount_independently_verified":False,"encryption_independently_verified":False}
