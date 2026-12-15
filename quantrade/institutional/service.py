from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import connect
from .domain import (
    CaseStatus,
    DecisionAction,
    EventTriageAction,
    FixtureEventTriagePolicy,
    Materiality,
    TimingMode,
)


class InvalidTransition(ValueError):
    pass


class ImmutableRecordError(ValueError):
    pass


TRANSITIONS = {
    CaseStatus.OPEN: {CaseStatus.INSTITUTIONAL_REVIEW, CaseStatus.RESEARCH},
    CaseStatus.INSTITUTIONAL_REVIEW: {CaseStatus.COMMITTEE},
    CaseStatus.RESEARCH: {CaseStatus.PORTFOLIO_REVIEW},
    CaseStatus.PORTFOLIO_REVIEW: {CaseStatus.RISK_REVIEW},
    CaseStatus.RISK_REVIEW: {CaseStatus.ADVERSARIAL_REVIEW},
    CaseStatus.ADVERSARIAL_REVIEW: {CaseStatus.COMMITTEE},
    CaseStatus.COMMITTEE: {CaseStatus.FOUNDER_PENDING, CaseStatus.DECIDED},
    CaseStatus.FOUNDER_PENDING: {CaseStatus.DECIDED, CaseStatus.RESEARCH},
    CaseStatus.DECIDED: {CaseStatus.DECISION_MANAGEMENT, CaseStatus.CLOSED},
    CaseStatus.DECISION_MANAGEMENT: {CaseStatus.EXECUTION_PENDING},
    CaseStatus.EXECUTION_PENDING: {CaseStatus.OUTCOME_TRACKING},
    CaseStatus.OUTCOME_TRACKING: {CaseStatus.CLOSED},
    CaseStatus.CLOSED: set(),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class InstitutionalKernel:
    def __init__(self, db_path: str = ":memory:", policy=None):
        self.conn = connect(db_path)
        self.policy = policy or FixtureEventTriagePolicy()

    def close(self) -> None:
        self.conn.close()

    def _next_case_id(self) -> str:
        year = datetime.now(timezone.utc).year
        prefix = f"QT-{year}-"
        rows = self.conn.execute(
            "SELECT case_id FROM cases WHERE case_id LIKE ?", (prefix + "%",)
        ).fetchall()
        numbers = []
        for row in rows:
            try:
                numbers.append(int(row["case_id"].rsplit("-", 1)[1]))
            except (ValueError, IndexError):
                continue
        return f"{prefix}{(max(numbers, default=0) + 1):04d}"

    def _ledger(self, aggregate_type: str, aggregate_id: str, event_type: str, payload: dict) -> None:
        prev = self.conn.execute(
            "SELECT event_hash FROM ledger_events ORDER BY ledger_id DESC LIMIT 1"
        ).fetchone()
        previous_hash = prev["event_hash"] if prev else None
        occurred_at = _now()
        body = _json({
            "aggregate_type": aggregate_type,
            "aggregate_id": aggregate_id,
            "event_type": event_type,
            "payload": payload,
            "occurred_at": occurred_at,
            "previous_hash": previous_hash,
        })
        event_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
        self.conn.execute(
            """INSERT INTO ledger_events
            (aggregate_type, aggregate_id, event_type, payload, occurred_at, previous_hash, event_hash)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (aggregate_type, aggregate_id, event_type, _json(payload), occurred_at, previous_hash, event_hash),
        )

    def ingest_event(
        self,
        event_type: str,
        source: str,
        subject: str,
        payload: dict,
        *,
        event_id: str | None = None,
        case_id: str | None = None,
        title: str | None = None,
    ) -> dict:
        event_id = event_id or _id("EVT")
        now = _now()
        result = self.policy.evaluate(event_type, payload)
        with self.conn:
            self.conn.execute(
                """INSERT INTO events
                (event_id,event_type,occurred_at,source,subject,payload,resolution_status,created_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                (event_id, event_type, now, source, subject, _json(payload), result.action.value, now),
            )
            self._ledger("Event", event_id, "EVENT_INGESTED", {
                "event_type": event_type, "triage": result.action.value
            })
            if result.action == EventTriageAction.INTERNAL_LOG:
                self._ledger("Event", event_id, "EVENT_RESOLVED_INTERNAL", {"reason": result.reason})
                return {"event_id": event_id, "case_id": None, "route": "INTERNAL"}

            cid = case_id or self._next_case_id()
            self.conn.execute(
                """INSERT INTO cases
                (case_id,title,trigger_event_id,subject,status,materiality,opened_at)
                VALUES (?,?,?,?,?,?,?)""",
                (cid, title or f"Review: {subject}", event_id, subject, CaseStatus.OPEN.value, None, now),
            )
            self._ledger("Case", cid, "CASE_OPENED", {
                "trigger_event_id": event_id,
                "materiality": None,
                "reason": result.reason,
            })
            return {"event_id": event_id, "case_id": cid, "route": "CASE_OPEN"}

    def get_case(self, case_id: str) -> dict:
        row = self.conn.execute("SELECT * FROM cases WHERE case_id=?", (case_id,)).fetchone()
        if not row:
            raise KeyError(case_id)
        return dict(row)

    def transition(self, case_id: str, target: CaseStatus | str) -> None:
        target = CaseStatus(target)
        from .governed_review import is_governed
        if is_governed(self,case_id) and target in {CaseStatus.COMMITTEE,CaseStatus.FOUNDER_PENDING,CaseStatus.DECIDED,CaseStatus.DECISION_MANAGEMENT,CaseStatus.EXECUTION_PENDING,CaseStatus.OUTCOME_TRACKING,CaseStatus.CLOSED}:
            raise InvalidTransition("GOVERNED_REFERENCE_ROUTE_REQUIRED_OR_AUTHORITY_INACTIVE")
        with self.conn:
            row = self.conn.execute(
                "SELECT status,version FROM cases WHERE case_id=?", (case_id,)
            ).fetchone()
            if not row:
                raise KeyError(case_id)
            current = CaseStatus(row["status"])
            if target not in TRANSITIONS[current]:
                raise InvalidTransition(f"{current.value} -> {target.value}")
            if target in {CaseStatus.COMMITTEE, CaseStatus.FOUNDER_PENDING}:
                self._assert_release_preflight(case_id)
            if target == CaseStatus.FOUNDER_PENDING:
                materiality = self.conn.execute(
                    "SELECT materiality FROM cases WHERE case_id=?", (case_id,)
                ).fetchone()["materiality"]
                if materiality != Materiality.HIGH.value:
                    raise InvalidTransition(
                        "Only a HIGH Case may enter FOUNDER_PENDING; assess materiality after institutional review"
                    )
            closed_at = _now() if target == CaseStatus.CLOSED else None
            self.conn.execute(
                "UPDATE cases SET status=?, version=version+1, closed_at=COALESCE(?,closed_at) WHERE case_id=?",
                (target.value, closed_at, case_id),
            )
            if target == CaseStatus.FOUNDER_PENDING:
                self.conn.execute(
                    "INSERT OR IGNORE INTO founder_desk(case_id,created_at) VALUES (?,?)",
                    (case_id, _now()),
                )
            self._ledger("Case", case_id, "CASE_TRANSITIONED", {
                "from": current.value, "to": target.value
            })

    def assess_materiality(
        self, case_id: str, materiality: Materiality | str, reason: str
    ) -> str:
        """Assign Case importance after institutional review and route Founder attention."""
        materiality = Materiality(materiality)
        row = self.conn.execute(
            "SELECT status FROM cases WHERE case_id=?", (case_id,)
        ).fetchone()
        if not row:
            raise KeyError(case_id)
        if CaseStatus(row["status"]) != CaseStatus.COMMITTEE:
            raise InvalidTransition("Materiality assessment requires COMMITTEE state")

        route = "INTERNAL_RESOLUTION"
        with self.conn:
            self.conn.execute(
                "UPDATE cases SET materiality=?, version=version+1 WHERE case_id=?",
                (materiality.value, case_id),
            )
            self.conn.execute("DELETE FROM founder_briefing_queue WHERE case_id=?", (case_id,))
            self.conn.execute("DELETE FROM founder_desk WHERE case_id=?", (case_id,))
            if materiality == Materiality.MEDIUM:
                self.conn.execute(
                    "INSERT INTO founder_briefing_queue(case_id,created_at) VALUES (?,?)",
                    (case_id, _now()),
                )
                route = "FOUNDER_BRIEFING"
            elif materiality == Materiality.HIGH:
                route = "FOUNDER_DESK"
            self._ledger("Case", case_id, "CASE_MATERIALITY_ASSESSED", {
                "materiality": materiality.value,
                "reason": reason,
                "route": route,
            })

        if materiality == Materiality.HIGH:
            self.transition(case_id, CaseStatus.FOUNDER_PENDING)
        return route

    def add_evidence(
        self,
        case_id: str,
        source: str,
        fact: str,
        provenance: dict,
        *,
        observed_at: str | None = None,
        fingerprint: str | None = None,
    ) -> str:
        """Attach sourced evidence, preserving observation time and optional idempotency."""
        if fingerprint:
            existing = self.conn.execute(
                "SELECT evidence_id FROM evidence_fingerprints WHERE case_id=? AND fingerprint=?",
                (case_id, fingerprint),
            ).fetchone()
            if existing:
                return existing["evidence_id"]

        eid = _id("EVD")
        now = _now()
        with self.conn:
            self.conn.execute(
                """INSERT INTO evidence
                (evidence_id,case_id,source,observed_at,fact,provenance,created_at)
                VALUES (?,?,?,?,?,?,?)""",
                (eid, case_id, source, observed_at or now, fact, _json(provenance), now),
            )
            if fingerprint:
                self.conn.execute(
                    """INSERT INTO evidence_fingerprints(case_id,fingerprint,evidence_id)
                    VALUES (?,?,?)""",
                    (case_id, fingerprint, eid),
                )
            self._ledger("Case", case_id, "EVIDENCE_ATTACHED", {
                "evidence_id": eid, "source": source, "fingerprint": fingerprint
            })
        return eid

    def add_snapshot(
        self,
        case_id: str,
        snapshot: dict,
        source: str = "fixture",
        *,
        as_of: str | None = None,
    ) -> str:
        """Attach a Portfolio snapshot while preserving its source as-of time.

        Historical integrations must pass the actual source snapshot timestamp.
        created_at remains the institutional persistence time.
        """
        sid = _id("SNP")
        now = _now()
        snapshot_as_of = as_of or now
        with self.conn:
            self.conn.execute(
                """INSERT INTO portfolio_snapshots
                (snapshot_id,case_id,as_of,source,snapshot,created_at) VALUES (?,?,?,?,?,?)""",
                (sid, case_id, snapshot_as_of, source, _json(snapshot), now),
            )
            self._ledger("Case", case_id, "PORTFOLIO_SNAPSHOT_ATTACHED", {"snapshot_id": sid})
        return sid

    def add_risk_assessment(self, case_id: str, snapshot_id: str, result: dict, policy_version: str) -> str:
        aid = _id("RSK")
        with self.conn:
            self.conn.execute(
                """INSERT INTO risk_assessments
                (assessment_id,case_id,snapshot_id,policy_version,result,created_at)
                VALUES (?,?,?,?,?,?)""",
                (aid, case_id, snapshot_id, policy_version, _json(result), _now()),
            )
            self._ledger("Case", case_id, "RISK_ASSESSED", {
                "assessment_id": aid, "policy_version": policy_version
            })
        return aid

    def add_position(
        self, case_id: str, office: str, stance: str, rationale: str,
        evidence_refs: list[str] | None = None, supersedes_id: str | None = None
    ) -> str:
        pid = _id("POS")
        with self.conn:
            self.conn.execute(
                """INSERT INTO institutional_positions
                (position_id,case_id,office,stance,rationale,evidence_refs,supersedes_id,created_at)
                VALUES (?,?,?,?,?,?,?,?)""",
                (pid, case_id, office, stance, rationale, _json(evidence_refs or []), supersedes_id, _now()),
            )
            self._ledger("Case", case_id, "POSITION_RECORDED", {
                "position_id": pid, "office": office, "stance": stance, "supersedes_id": supersedes_id
            })
        return pid

    def add_challenge(
        self,
        case_id: str,
        thesis: str,
        counter_thesis: str,
        unresolved: bool = True,
        *,
        office: str = "ARU",
    ) -> str:
        cid = _id("CHL")
        with self.conn:
            self.conn.execute(
                """INSERT INTO challenges
                (challenge_id,case_id,thesis_challenged,counter_thesis,unresolved,
                 created_at,office)
                VALUES (?,?,?,?,?,?,?)""",
                (cid, case_id, thesis, counter_thesis, int(unresolved), _now(), office),
            )
            self._ledger("Case", case_id, "CHALLENGE_RECORDED", {
                "challenge_id": cid, "unresolved": unresolved, "office": office
            })
        return cid

    def _latest_current_position(self, case_id: str, office: str) -> dict | None:
        row = self.conn.execute(
            """SELECT p.* FROM institutional_positions p
            WHERE p.case_id=? AND p.office=?
              AND NOT EXISTS (
                SELECT 1 FROM institutional_positions newer
                WHERE newer.supersedes_id=p.position_id
              )
            ORDER BY p.created_at DESC LIMIT 1""",
            (case_id, office),
        ).fetchone()
        return dict(row) if row else None

    def committee_readiness(self, case_id: str) -> dict:
        """Compute Committee entry from durable artifacts, never stage order."""
        if not self.conn.execute(
            "SELECT 1 FROM cases WHERE case_id=?", (case_id,)
        ).fetchone():
            raise KeyError(case_id)

        evidence = self.conn.execute(
            """SELECT evidence_id FROM evidence
            WHERE case_id=? ORDER BY created_at DESC LIMIT 1""",
            (case_id,),
        ).fetchone()
        portfolio_position = self._latest_current_position(case_id, "SPMG")
        risk_position = self._latest_current_position(case_id, "IPRO")
        risk = self.conn.execute(
            """SELECT r.assessment_id,r.snapshot_id
            FROM risk_assessments r
            JOIN portfolio_snapshots s ON s.snapshot_id=r.snapshot_id
            WHERE r.case_id=? AND s.case_id=?
            ORDER BY r.created_at DESC LIMIT 1""",
            (case_id, case_id),
        ).fetchone()
        challenge = self.conn.execute(
            """SELECT challenge_id FROM challenges
            WHERE case_id=? AND office='ARU'
            ORDER BY created_at DESC LIMIT 1""",
            (case_id,),
        ).fetchone()
        unresolved = [
            r["challenge_id"] for r in self.conn.execute(
                """SELECT challenge_id FROM challenges
                WHERE case_id=? AND office='ARU' AND unresolved=1
                ORDER BY created_at""",
                (case_id,),
            )
        ]

        artifacts = {
            "evidence_id": evidence["evidence_id"] if evidence else None,
            "portfolio_position_id": (
                portfolio_position["position_id"] if portfolio_position else None
            ),
            "risk_assessment_id": risk["assessment_id"] if risk else None,
            "portfolio_snapshot_id": risk["snapshot_id"] if risk else None,
            "risk_position_id": risk_position["position_id"] if risk_position else None,
            "adversarial_challenge_id": (
                challenge["challenge_id"] if challenge else None
            ),
        }
        missing = [
            name for name, artifact_id in artifacts.items()
            if artifact_id is None
        ]
        # Snapshot is a required dependency of RiskAssessment, not a separate
        # human workstream. Keep it explicit in artifacts but avoid duplicate
        # missing messages when the assessment itself is absent.
        if (
            "risk_assessment_id" in missing
            and "portfolio_snapshot_id" in missing
        ):
            missing.remove("portfolio_snapshot_id")

        return {
            "ready": not missing,
            "artifacts": artifacts,
            "missing": missing,
            "unresolved_challenge_ids": unresolved,
        }

    def enter_committee(self, case_id: str, *, governed_plan=None, checked_at=None) -> dict:
        """Enter Committee only when the parallel artifact gate is satisfied."""
        self._assert_release_preflight(case_id)
        readiness = self.committee_readiness(case_id)
        if not readiness["ready"]:
            raise InvalidTransition(
                "Committee artifact gate missing: " + ", ".join(readiness["missing"])
            )

        row = self.conn.execute(
            "SELECT status FROM cases WHERE case_id=?", (case_id,)
        ).fetchone()
        current = CaseStatus(row["status"])
        allowed = {
            CaseStatus.OPEN,
            CaseStatus.INSTITUTIONAL_REVIEW,
            CaseStatus.RESEARCH,
            CaseStatus.PORTFOLIO_REVIEW,
            CaseStatus.RISK_REVIEW,
            CaseStatus.ADVERSARIAL_REVIEW,
        }
        if current not in allowed:
            raise InvalidTransition(
                f"{current.value} cannot enter COMMITTEE through artifact gate"
            )

        with self.conn:
            from .governed_review import is_governed,check
            if is_governed(self,case_id):
                if not self.conn.in_transaction:self.conn.execute("BEGIN IMMEDIATE")
                # The explicit checked_at is a fixture clock only; no authority
                # can be granted through this scenario route.
                try:readiness=check(self,case_id,governed_plan,checked_at or _now())
                except (ValueError,KeyError,TypeError,sqlite3.Error) as e:
                    raise InvalidTransition("GOVERNED_COMMITTEE_BLOCKED") from e
                if self.get_case(case_id)["status"]!=current.value:raise InvalidTransition("CASE_CHANGED")
            self.conn.execute(
                """UPDATE cases SET status=?,version=version+1
                WHERE case_id=?""",
                (CaseStatus.COMMITTEE.value, case_id),
            )
            self._ledger(
                "Case",
                case_id,
                "COMMITTEE_GATE_ENTERED",
                {
                    "from": current.value,
                    "artifacts": readiness["artifacts"],
                    "unresolved_challenge_ids": readiness[
                        "unresolved_challenge_ids"
                    ],
                },
            )
        return readiness

    def build_committee_package(
        self, case_id: str, proposed_action: str, unresolved_questions: list[str]
    ) -> dict:
        positions = [dict(r) for r in self.conn.execute(
            "SELECT * FROM institutional_positions WHERE case_id=? ORDER BY created_at", (case_id,)
        )]
        challenges = [dict(r) for r in self.conn.execute(
            "SELECT * FROM challenges WHERE case_id=? ORDER BY created_at", (case_id,)
        )]
        package = {
            "case_id": case_id,
            "positions": positions,
            "challenges": challenges,
            "unresolved_questions": unresolved_questions,
            "proposed_action": proposed_action,
        }
        pid = _id("ICP")
        with self.conn:
            self.conn.execute(
                """INSERT INTO committee_packages
                (package_id,case_id,proposed_action,unresolved_questions,package_json,generated_at)
                VALUES (?,?,?,?,?,?)""",
                (pid, case_id, proposed_action, _json(unresolved_questions), _json(package), _now()),
            )
            self._ledger("Case", case_id, "COMMITTEE_PACKAGE_CREATED", {
                "package_id": pid, "challenge_count": len(challenges), "position_count": len(positions)
            })
        package["package_id"] = pid
        return package

    def _assert_release_preflight(self, case_id: str) -> None:
        # A verification-only event cannot be promoted by a caller skipping the
        # normal bridge. The original event is checked even after a crash
        # before the separate audit marker was appended.
        row = self.conn.execute(
            "SELECT e.source,e.payload FROM cases c JOIN events e ON e.event_id=c.trigger_event_id WHERE c.case_id=?",
            (case_id,),
        ).fetchone()
        if row and row["source"] == "RELEASE_VERIFICATION":
            raise InvalidTransition("RELEASE_PREFLIGHT_BLOCKED")
        if self.conn.execute(
            "SELECT 1 FROM ledger_events WHERE aggregate_type='Case' AND aggregate_id=? AND event_type='RELEASE_PREFLIGHT_BLOCKED' LIMIT 1",
            (case_id,),
        ).fetchone():
            raise InvalidTransition("RELEASE_PREFLIGHT_BLOCKED")

    def _assert_no_risk_veto(self, case_id: str) -> None:
        """Fail closed on explicit blockers. Legacy PAPER fixtures have no live authority.

        A veto cannot be removed by adding a newer arbitrary stance. Until a
        governed, version-bound Risk resolution exists, keep historical VETO
        sticky within the case. HOLD/REJECT/RESEARCH remain available.
        """
        self._assert_release_preflight(case_id)
        rows = self.conn.execute(
            "SELECT stance FROM institutional_positions WHERE case_id=? AND office='IPRO'",
            (case_id,),
        ).fetchall()
        if any(str(row["stance"]).upper() == "VETO" for row in rows):
            raise InvalidTransition("RISK_VETO")
        position = self._latest_current_position(case_id, "IPRO")
        if position and str(position["stance"]).upper() in {
            "REQUIRE_MORE_INFORMATION", "STALE", "UNKNOWN"
        }:
            raise InvalidTransition("RISK_INFORMATION_BLOCKED")
        opinions = []
        for row in self.conn.execute(
            "SELECT result FROM risk_assessments WHERE case_id=? ORDER BY created_at, rowid",
            (case_id,),
        ):
            result = json.loads(row["result"])
            if isinstance(result, dict) and result.get("schema") == "quantrade_risk_opinion_v1":
                opinions.append(result.get("status"))
        if "VETO" in opinions:
            raise InvalidTransition("RISK_VETO")
        if opinions and opinions[-1] not in {"PASS", "PASS_WITH_LIMITS"}:
            raise InvalidTransition("RISK_INFORMATION_BLOCKED")

    def decide(self, case_id: str, action: DecisionAction | str, founder_note: str) -> str:
        action = DecisionAction(action)
        current = CaseStatus(self.get_case(case_id)["status"])
        from .governed_review import is_governed
        if is_governed(self,case_id):raise InvalidTransition("SCENARIO_HAS_NO_APPROVAL_AUTHORITY")
        if current != CaseStatus.FOUNDER_PENDING:
            raise InvalidTransition("Founder decision requires FOUNDER_PENDING")
        did = _id("DEC")
        with self.conn:
            if not self.conn.in_transaction:
                self.conn.execute("BEGIN IMMEDIATE")
            if CaseStatus(self.get_case(case_id)["status"]) != CaseStatus.FOUNDER_PENDING:
                raise InvalidTransition("Founder decision requires FOUNDER_PENDING")
            if action == DecisionAction.APPROVE:
                self._assert_no_risk_veto(case_id)
            self.conn.execute(
                """INSERT INTO decisions
                (decision_id,case_id,action,founder_note,decided_at) VALUES (?,?,?,?,?)""",
                (did, case_id, action.value, founder_note, _now()),
            )
            self.conn.execute("DELETE FROM founder_desk WHERE case_id=?", (case_id,))
            self._ledger("Case", case_id, "FOUNDER_DECISION_RECORDED", {
                "decision_id": did, "action": action.value
            })
        # RESEARCH is a Founder instruction to reopen institutional work, not a terminal decision.
        # The decision record itself remains immutable in the ledger.
        if action == DecisionAction.RESEARCH:
            self.transition(case_id, CaseStatus.RESEARCH)
        else:
            self.transition(case_id, CaseStatus.DECIDED)
        return did

    def update_decision(self, decision_id: str, **changes) -> None:
        raise ImmutableRecordError(
            "InvestmentDecision is immutable; create an explicit superseding record instead"
        )

    def create_decision_plan(
        self, decision_id: str, timing_mode: TimingMode | str, condition_text: str | None = None
    ) -> str:
        timing_mode = TimingMode(timing_mode)
        decision = self.conn.execute(
            "SELECT case_id,action FROM decisions WHERE decision_id=?", (decision_id,)
        ).fetchone()
        if not decision:
            raise KeyError(decision_id)
        if decision["action"] != DecisionAction.APPROVE.value:
            raise ValueError("DecisionPlan requires an approved decision")
        pid = _id("PLN")
        with self.conn:
            if not self.conn.in_transaction:
                self.conn.execute("BEGIN IMMEDIATE")
            self._assert_no_risk_veto(decision["case_id"])
            self.conn.execute(
                """INSERT INTO decision_plans
                (plan_id,decision_id,timing_mode,condition_text,status,created_at)
                VALUES (?,?,?,?,?,?)""",
                (pid, decision_id, timing_mode.value, condition_text, "PLANNED", _now()),
            )
            self._ledger("Case", decision["case_id"], "DECISION_PLAN_CREATED", {
                "plan_id": pid, "timing_mode": timing_mode.value
            })
        return pid

    def record_simulated_execution(self, plan_id: str, details: dict) -> str:
        plan = self.conn.execute(
            """SELECT p.plan_id,d.case_id FROM decision_plans p
               JOIN decisions d ON d.decision_id=p.decision_id WHERE p.plan_id=?""", (plan_id,)
        ).fetchone()
        if not plan:
            raise KeyError(plan_id)
        eid = _id("EXE")
        with self.conn:
            if not self.conn.in_transaction:
                self.conn.execute("BEGIN IMMEDIATE")
            self._assert_no_risk_veto(plan["case_id"])
            self.conn.execute(
                """INSERT INTO execution_records
                (execution_id,plan_id,mode,status,details,executed_at)
                VALUES (?,?,?,?,?,?)""",
                (eid, plan_id, "SIMULATED", "RECORDED", _json(details), _now()),
            )
            self._ledger("Case", plan["case_id"], "SIMULATED_EXECUTION_RECORDED", {
                "execution_id": eid, "broker_side_effect": False
            })
        return eid

    def schedule_reviews(self, case_id: str, horizons=(30, 90)) -> list[str]:
        ids = []
        now = datetime.now(timezone.utc)
        with self.conn:
            for days in horizons:
                rid = _id("REV")
                due = (now + timedelta(days=days)).isoformat()
                self.conn.execute(
                    """INSERT INTO review_schedules
                    (review_id,case_id,horizon_days,due_at,status) VALUES (?,?,?,?,?)""",
                    (rid, case_id, days, due, "SCHEDULED"),
                )
                ids.append(rid)
                self._ledger("Case", case_id, "OUTCOME_REVIEW_SCHEDULED", {
                    "review_id": rid, "horizon_days": days
                })
        return ids

    def ledger(self, aggregate_id: str | None = None) -> list[dict]:
        if aggregate_id:
            rows = self.conn.execute(
                "SELECT * FROM ledger_events WHERE aggregate_id=? ORDER BY ledger_id", (aggregate_id,)
            )
        else:
            rows = self.conn.execute("SELECT * FROM ledger_events ORDER BY ledger_id")
        return [dict(r) for r in rows]

    def record_activity(self, aggregate_type: str, aggregate_id: str, event_type: str, payload: dict) -> None:
        """Public append-only activity hook for sibling institutional runtimes."""
        with self.conn:
            self._ledger(aggregate_type, aggregate_id, event_type, payload)

    def verify_ledger_chain(self) -> bool:
        previous_hash = None
        for row in self.conn.execute("SELECT * FROM ledger_events ORDER BY ledger_id"):
            if row["previous_hash"] != previous_hash:
                return False
            body = _json({
                "aggregate_type": row["aggregate_type"],
                "aggregate_id": row["aggregate_id"],
                "event_type": row["event_type"],
                "payload": json.loads(row["payload"]),
                "occurred_at": row["occurred_at"],
                "previous_hash": row["previous_hash"],
            })
            expected = hashlib.sha256(body.encode("utf-8")).hexdigest()
            if expected != row["event_hash"]:
                return False
            previous_hash = row["event_hash"]
        return True

    def founder_desk(self) -> list[str]:
        return [r["case_id"] for r in self.conn.execute("SELECT case_id FROM founder_desk")]

    def briefing_queue(self) -> list[str]:
        return [r["case_id"] for r in self.conn.execute("SELECT case_id FROM founder_briefing_queue")]
