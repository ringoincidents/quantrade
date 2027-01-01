"""Bounded owner-local reference-only close transport; never verifies finality.

Reuses the existing entitlement probe transport and reviewed provider parsers.
No calls on construction, no implicit vendor fallback, no credential logging.
This module is not an approved scheduler or data-rights attestation.
"""
from datetime import date, datetime, timezone
import logging
import re

from . import local_report as report
from .provider_probe import request_json
from .reference_attempts import AttemptBudget, KST
from .session_calendar import price_reference_candidates, require_aware

KRX_ENDPOINTS = frozenset(("stk_bydd_trd", "ksq_bydd_trd"))
MAX_INSTRUMENTS = 3


class ReferenceClose:
    def __init__(self, routes, *, krx_key="", massive_key="", reference_confirmed=False,
                 budget=None, request=request_json, clock=lambda: datetime.now(timezone.utc)):
        if reference_confirmed is not True:
            raise ValueError("REFERENCE_CONFIRMATION_REQUIRED")
        if not isinstance(routes,dict) or not 1<=len(routes)<=MAX_INSTRUMENTS:
            raise ValueError("REFERENCE_SCOPE")
        for instrument,route in routes.items():
            venue=report.market(instrument)
            symbol=instrument.split(":",1)[1]
            if venue=="KRX":
                if not re.fullmatch(r"[0-9]{6}",symbol) or route not in KRX_ENDPOINTS:
                    raise ValueError("REFERENCE_ROUTE")
            elif route!="MASSIVE" or not re.fullmatch(r"[A-Z][A-Z0-9.]{0,14}",symbol):
                raise ValueError("REFERENCE_ROUTE")
        if not isinstance(budget,AttemptBudget):
            raise ValueError("DURABLE_ATTEMPT_BUDGET_REQUIRED")
        self.budget=budget
        self.routes=dict(routes)
        self.keys={"KRX":krx_key,"MASSIVE":massive_key}
        self.request=request
        self.clock=clock
        self.used=set()
        self.attempts=0

    def __call__(self,instrument,session,*,dispatch_check=None):
        venue=report.market(instrument)
        if instrument not in self.routes or not isinstance(session,date) or isinstance(session,datetime):
            raise ValueError("REFERENCE_SCOPE")
        if instrument in self.used or self.attempts>=MAX_INSTRUMENTS:
            raise ValueError("REFERENCE_ATTEMPT_LIMIT")
        route=self.routes[instrument]
        start=self.clock()
        if session.isoformat()!=price_reference_candidates(start)["KRX" if venue=="KRX" else "US"]:
            logging.getLogger(__name__).warning("F08_REFERENCE_SESSION_MISMATCH stage=BEFORE_RESERVE")
            raise ValueError("REFERENCE_SESSION_MISMATCH")
        provider="KRX" if venue=="KRX" else "MASSIVE"
        key=self.keys[provider]
        if not isinstance(key,str) or not key:
            raise OSError("CLOSE_SOURCE_UNAVAILABLE")
        self.used.add(instrument)
        self.attempts+=1
        if venue=="KRX":
            url="https://data-dbg.krx.co.kr/svc/apis/sto/"+route+"?basDd="+session.strftime("%Y%m%d")
            header="AUTH_KEY"
            extra={"endpoint":route}
        else:
            symbol=instrument.split(":",1)[1]
            url="https://api.massive.com/v1/open-close/"+symbol+"/"+session.isoformat()+"?adjusted=false"
            header="Authorization"
            key="Bearer "+key
            extra={"adjusted":False}
        if not callable(dispatch_check):
            raise ValueError("REFERENCE_DISPATCH_CHECK_REQUIRED")
        reserved_at=self.clock()
        require_aware(reserved_at)
        if reserved_at<start:
            raise ValueError("REFERENCE_CLOCK_REGRESSION")
        self.budget.reserve(instrument,session,reserved_at)
        # The committed slot stays consumed even if the final check denies.
        # A lock wait or fsync can outlive a previously checked approval.
        if dispatch_check() is not True:
            raise ValueError("REFERENCE_APPROVAL_CHANGED")
        self.budget.check_identity()
        dispatched_at=self.clock()
        require_aware(dispatched_at)
        if dispatched_at<reserved_at or dispatched_at.astimezone(KST).date()!=reserved_at.astimezone(KST).date():
            raise ValueError("REFERENCE_CLOCK_REGRESSION")
        if session.isoformat()!=price_reference_candidates(dispatched_at)["KRX" if venue=="KRX" else "US"]:
            logging.getLogger(__name__).warning("F08_REFERENCE_SESSION_MISMATCH stage=BEFORE_DISPATCH")
            raise ValueError("REFERENCE_SESSION_MISMATCH")
        # Check again after the clock and session lookups, then before acceptance.
        self.budget.check_identity()
        status,payload=self.request(url,header,key)
        finished=self.clock()
        require_aware(finished)
        if finished<dispatched_at:
            raise ValueError("REFERENCE_CLOCK_REGRESSION")
        if (finished.astimezone(KST).date()!=dispatched_at.astimezone(KST).date()
                or session.isoformat()!=price_reference_candidates(finished)["KRX" if venue=="KRX" else "US"]):
            logging.getLogger(__name__).warning("F08_REFERENCE_SESSION_MISMATCH stage=AFTER_RESPONSE")
            raise ValueError("REFERENCE_SESSION_MISMATCH")
        self.budget.check_identity()
        if status!="HTTP_200" or payload is None:
            raise OSError("CLOSE_SOURCE_UNAVAILABLE")
        return dict(payload=payload,retrieved_at=finished,revision=1,**extra)
