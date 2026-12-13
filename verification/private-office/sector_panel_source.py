"""Offline adapter for authorized dated sector-source records.

No fetching, storage, synthetic substitution, or assertion of source rights.
The caller supplies a normalized source bundle with the actual vintage
timestamps and per-session membership observations. This is not a KRX
wire-format client. The existing sector_rotation engine validates the panel.
"""
from decimal import Decimal, localcontext
from sector_rotation import analyze, amount, WINDOW
from feature_bridge import Blocked, digest, evidence, instant, iso_day, need

MAX_SECTORS=32
MAX_MEMBERS=1000

def _dated(rows, sessions):
    need(isinstance(rows,list) and len(rows)==len(sessions),"SOURCE_SESSION_COUNT")
    result={}
    for row in rows:
        day=iso_day(row["session"])
        need(day in sessions and day not in result,"SOURCE_SESSION_IDENTITY")
        session=sessions[day]
        need(instant(session["close_at"])<=instant(row["available_at"])<=instant(session["cutoff_at"]),"SOURCE_VINTAGE")
        result[day]=row
    return result

def _index_rows(series, sessions, basis, kind):
    need(series["kind"]==kind and evidence(series["id"]) and evidence(series["source_ref"]),"INDEX_SOURCE")
    need(all(series[k]==v for k,v in basis.items()),"INDEX_BASIS")
    return _dated(series["rows"],sessions)

def build_panel(bundle, *, as_of):
    result={"state":"BLOCKED","reason":"SECTOR_SOURCE_MISSING","panel":None,
            "rights_independently_verified":False,"decision_authorized":False,"order_authorized":False}
    if bundle is None:return result
    try:
        need(bundle["schema"]=="QT-SECTOR-SOURCE-v1" and bundle["mode"] in ("OBSERVED","SYNTHETIC"),"SOURCE_SCHEMA")
        need(all(evidence(bundle[k]) for k in ("calendar_ref","universe_ref","market","currency","source_ref")),"SOURCE_PROVENANCE")
        if bundle["mode"]=="OBSERVED":
            need(bundle.get("rights_declared") is True and evidence(bundle.get("rights_ref")),"SOURCE_RIGHTS_UNCONFIRMED")
        now=instant(as_of)
        need(instant(bundle["available_at"])<=now,"SOURCE_NOT_AVAILABLE")
        rows=bundle["sessions"]
        need(isinstance(rows,list) and len(rows)==WINDOW,"SOURCE_WINDOW")
        sessions={}
        for r in rows:
            day=iso_day(r["session"])
            need(day not in sessions and (not sessions or day>next(reversed(sessions))),"SOURCE_SESSION_ORDER")
            need(instant(r["close_at"])<=instant(r["cutoff_at"])<=instant(bundle["available_at"]),"SOURCE_CUTOFF")
            sessions[day]=r
        basis={k:bundle[k] for k in ("market","currency","return_basis")}
        benchmark=bundle["benchmark"]
        idx=_index_rows(benchmark,sessions,basis,"MARKET_INDEX")
        benchmark_out={**basis,"id":benchmark["id"],"kind":"MARKET_INDEX","source_ref":benchmark["source_ref"],
            "rows":[{"session":day.isoformat(),"close":str(amount(idx[day]["close"],positive=True)),
                "available_at":idx[day]["available_at"]} for day in sessions]}
        sectors=bundle["sectors"]
        need(isinstance(sectors,list) and 2<=len(sectors)<=MAX_SECTORS,"SOURCE_SECTOR_COUNT")
        output=[]
        with localcontext() as ctx:
            ctx.prec=50
            for sector in sectors:
                idx=_index_rows(sector,sessions,basis,"SECTOR_INDEX")
                need(evidence(sector["membership_source_ref"]) and evidence(sector["member_trading_source_ref"]),"MEMBER_SOURCE")
                rosters=_dated(sector["membership"],sessions)
                trading=_dated(sector["member_trading"],sessions)
                out=[]
                for day, session in sessions.items():
                    roster=rosters[day]
                    # Snapshot publication and effective membership are separate:
                    # roster must be known by the close it describes.
                    need(instant(roster["effective_at"])<=instant(session["close_at"]) and
                         instant(roster["membership_known_at"])<=instant(session["close_at"]),"MEMBERSHIP_NOT_POINT_IN_TIME")
                    ids=roster["member_ids"]
                    need(isinstance(ids,list) and 0<len(ids)<=MAX_MEMBERS and all(evidence(x) for x in ids) and len(set(ids))==len(ids),"MEMBER_ROSTER")
                    member_rows=trading[day]["members"]
                    need(isinstance(member_rows,list) and len(member_rows)==len(ids),"MEMBER_COVERAGE")
                    seen=set();up=0;volume=Decimal(0);value=Decimal(0)
                    for member in member_rows:
                        asset=member["id"]
                        need(asset in ids and asset not in seen,"MEMBER_IDENTITY")
                        seen.add(asset)
                        need(member["currency"]==basis["currency"],"MEMBER_CURRENCY")
                        change=Decimal(str(member["change_pct"]))
                        need(type(member["change_pct"]) in (int,float,str) and change.is_finite() and abs(change)<=Decimal("1000000"),"MEMBER_CHANGE")
                        up+=int(change>0)
                        volume+=amount(member["volume"])
                        value+=amount(member["traded_value"])
                    # Earliest usable combined observation is the latest component receipt.
                    known=max(idx[day]["available_at"],roster["available_at"],trading[day]["available_at"],key=instant)
                    out.append({"session":day.isoformat(),"close":str(amount(idx[day]["close"],positive=True)),
                        "available_at":known,"membership_sha256":digest(sorted(ids)),"member_count":len(ids),
                        "observed_members":len(seen),"advancing":up,"volume":str(volume),"traded_value":str(value)})
                output.append({**basis,"id":sector["id"],"kind":"SECTOR_INDEX","source_ref":sector["source_ref"],
                    "membership_source_ref":sector["membership_source_ref"],"member_trading_source_ref":sector["member_trading_source_ref"],"rows":out})
        panel={**basis,"mode":bundle["mode"],"timezone":bundle["timezone"],"calendar_ref":bundle["calendar_ref"],
            "universe_ref":bundle["universe_ref"],"sector_ids":bundle["sector_ids"],
            "universe_available_at":bundle["universe_available_at"],"available_at":bundle["available_at"],
            "sessions":rows,"benchmark":benchmark_out,"sectors":output,
            "source_bundle_sha256":digest(bundle),"source_ref":bundle["source_ref"],
            "rights_independently_verified":False}
        assessed=analyze(panel,as_of)
        need(assessed["state"] in ("SYNTHETIC_ONLY","OBSERVED_REFERENCE"),assessed["reason"])
        result.update(state="PANEL_READY_REFERENCE",reason=None,panel=panel)
    except Blocked as exc:
        result["reason"]=str(exc)
    except (KeyError,TypeError,ValueError,ArithmeticError):
        result["reason"]="INVALID_OR_MISSING_SECTOR_SOURCE"
    return result

def market_facts_bridge(facts,bundle,*,as_of):
    """Explicit caller-supplied bridge. Never overwrite an existing panel."""
    result=build_panel(bundle,as_of=as_of)
    if "SECTOR_ROTATION_PANEL" in facts:raise ValueError("SECTOR_PANEL_ALREADY_PRESENT")
    if result["panel"] is None:return dict(facts),result
    return {**facts,"SECTOR_ROTATION_PANEL":result["panel"]},result
