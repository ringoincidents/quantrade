"""Local, read-only SOP ledger joins shared by the runner and publisher."""
from datetime import datetime
import hashlib
import json


def check_start(conn, start, started_at):
    # Older starts did not identify the slot. Never infer their slot from
    # the next scheduled day or from a later, unrelated result.
    if set(start) not in ({"work_order_id", "role"}, {"work_order_id", "role", "slot", "checked_at"}):
        raise ValueError("EXECUTION_SCOPE")
    work = conn.execute("""SELECT issuer_type,status,constraints_json FROM work_orders
        WHERE work_order_id=?""", (start["work_order_id"],)).fetchone()
    if not work or tuple(work[:2]) != ("SOP_REFERENCE", "BLOCKED"):
        raise ValueError("EXECUTION_WORK")
    occurrence = json.loads(work[2])["occurrence"]
    if occurrence["owner"] != start["role"] or occurrence["trigger"] != "SCHEDULED":
        raise ValueError("EXECUTION_WORK")
    if "slot" in start:
        checked = datetime.fromisoformat(start["checked_at"])
        if (not isinstance(start["slot"], str) or not start["slot"]
                or checked.utcoffset() is None or checked > datetime.fromisoformat(started_at)):
            raise ValueError("EXECUTION_CHECK")
    return occurrence


def check_result(conn, start, occurrence, start_id, started_at, artifact_id, state):
    wid = start["work_order_id"]
    artifact = conn.execute("""SELECT metadata_json,content_ref FROM artifacts
        WHERE artifact_id=? AND work_order_id=? AND artifact_type='SOP_REFERENCE_ATTEMPT'""",
        (artifact_id, wid)).fetchone()
    if not artifact:
        raise ValueError("EXECUTION_ARTIFACT")
    raw, ref = artifact
    result = json.loads(raw)
    if (result["schema"] != "QT-SOP-ATTEMPT-v1" or result["role"] != start["role"]
            or result["sop_key"] != occurrence["key"] or result["receiver"] != occurrence["receiver"]
            or result["state"] != state or state not in ("PARTIAL_REFERENCE", "BLOCKED")
            or ref != "sop-attempt:" + result["slot"]
            or ("slot" in start and (start["slot"], start["checked_at"]) != (result["slot"], result["checked_at"]))
            or datetime.fromisoformat(result["checked_at"]) > datetime.fromisoformat(started_at)
            or any(result[k] is not False for k in ("order_authorized", "decision_authorized",
                                                   "independent_review", "handoff_accepted"))):
        raise ValueError("EXECUTION_RESULT")
    receipts = conn.execute("""SELECT ledger_id,payload FROM ledger_events WHERE aggregate_type='WorkOrder'
        AND aggregate_id=? AND event_type='SOP_REFERENCE_ATTEMPT_RECORDED'
        AND json_extract(payload,'$.artifact_id')=?""", (wid, artifact_id)).fetchall()
    if len(receipts) != 1 or receipts[0][0] <= start_id:
        raise ValueError("EXECUTION_SEQUENCE")
    receipt = json.loads(receipts[0][1])
    if (receipt["result_sha256"] != hashlib.sha256(raw.encode()).hexdigest()
            or receipt["state"] != state or receipt["handoff_accepted"] is not False):
        raise ValueError("EXECUTION_RECEIPT")
    return receipts[0][0]


def used_slots(conn, work_ids):
    """Require a one-to-one receipt/artifact join before any same-work retry.

    A missing artifact with a surviving receipt must never free a consumed
    slot. Isolate the affected work, including if its content reference moved.
    """
    slots, invalid = {}, set()
    if not work_ids:
        return slots, invalid
    marks = ",".join("?" for _ in work_ids)
    rows = conn.execute(f"""SELECT e.aggregate_id,e.payload,a.artifact_id,a.content_ref,a.metadata_json
        FROM ledger_events e LEFT JOIN artifacts a
            ON a.artifact_id=json_extract(e.payload,'$.artifact_id')
            AND a.work_order_id=e.aggregate_id AND a.artifact_type='SOP_REFERENCE_ATTEMPT'
        WHERE e.aggregate_type='WorkOrder' AND e.event_type='SOP_REFERENCE_ATTEMPT_RECORDED'
        AND e.aggregate_id IN ({marks})""", tuple(work_ids))
    for wid, payload, aid, ref, raw in rows:
        try:
            receipt = json.loads(payload)
            result = json.loads(raw)
            if ((wid, ref) in slots or ref != "sop-attempt:" + result["slot"]
                    or receipt["result_sha256"] != hashlib.sha256(raw.encode()).hexdigest()
                    or receipt["state"] != result["state"] or receipt["handoff_accepted"] is not False):
                invalid.add(wid)
            slots[wid, ref] = aid
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            invalid.add(wid)
    for wid, ref, aid in conn.execute(f"""SELECT work_order_id,content_ref,artifact_id FROM artifacts
            WHERE artifact_type='SOP_REFERENCE_ATTEMPT' AND work_order_id IN ({marks})""", tuple(work_ids)):
        if slots.get((wid, ref)) != aid:
            invalid.add(wid)
    return slots, invalid


def recovery_record(conn, start, occurrence, start_id, at):
    """Reconstruct the append-only finding, also on publisher read-back.

    Earlier writers committed the artifact before their execution terminal.
    A matching adjacent receipt can prove the result exists. It cannot prove
    when the process ended. Later checks and missed slots are independent.
    """
    wid = start["work_order_id"]
    unknown = {**start, "resolution": "NO_LINKED_RESULT"}
    event = conn.execute("""SELECT aggregate_type,aggregate_id,event_type,payload
        FROM ledger_events WHERE ledger_id>? ORDER BY ledger_id LIMIT 1""", (start_id,)).fetchone()
    if not event or tuple(event[:3]) != ("WorkOrder", wid, "SOP_REFERENCE_ATTEMPT_RECORDED"):
        return unknown
    receipt = json.loads(event[3])
    aid, state = receipt["artifact_id"], receipt["state"]
    artifact = conn.execute("""SELECT metadata_json FROM artifacts WHERE artifact_id=?
        AND work_order_id=? AND artifact_type='SOP_REFERENCE_ATTEMPT'""", (aid, wid)).fetchone()
    if not artifact or hashlib.sha256(artifact[0].encode()).hexdigest() != receipt["result_sha256"]:
        raise ValueError("EXECUTION_RECEIPT")
    checked = datetime.fromisoformat(json.loads(artifact[0])["checked_at"])
    if checked > datetime.fromisoformat(at) or state == "MISSED_WINDOW":
        return unknown
    check_result(conn, start, occurrence, start_id, at, aid, state)
    return {**start, "resolution": "RESULT_ON_FILE", "artifact_id": aid, "state": state}
