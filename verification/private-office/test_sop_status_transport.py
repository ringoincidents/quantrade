"""Offline, synthetic status transport and backend boundary regression."""
from concurrent.futures import ThreadPoolExecutor
import ssl
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

import sop_status_backend as backend
import sop_status_transport as s

NOW = 1_800_000_000
RK, SK = b"a"*32, b"b"*32


def packet():
    base = {"schema": s.SCHEMA, "generated_at": NOW, "report_at": None,
            "issuer_count": 0, "required_cells": 0, "reference_cells": 0,
            "roles": {role: "UNAVAILABLE" for role in s.ROLES},
            "attempt_count": 1, "accepted": 0, "order_authorized": False}
    stale = {"role": "DATA", "state": "END_UNCONFIRMED_STALE",
             "started_at": NOW - 901, "ended_at": None}
    return {"schema": s.SCHEMA_V2, "base": base, "attempts": [], "execution": [stale],
            "quality": {"attempts_rejected": 1, "execution_rejected": 0, "report_rejected": False}}


class StatusTransportTests(unittest.TestCase):
    def setUp(self):
        self.guard = s.ReplayGuard(NOW - 100)

    def respond(self, obj, now=NOW, loader=packet):
        return s.respond_v2(obj, now, RK, SK, loader, replay_guard=self.guard)

    def test_request_profile(self):
        data=packet()
        row=dict(sender="DATA",receiver="TECH",parent="a"*16,child=None,state="OPEN",artifact=False)
        data["requests"]=dict(rows=[row],rejected=0)
        for profile in (s.V2_PROFILE,s.TRACE_PROFILE,s.REQUEST_PROFILE):
            obj=s.request_v2(NOW,RK,profile=profile)
            checked=s.verify_v2(obj,self.respond(obj,loader=lambda:data),NOW,SK)
            self.assertEqual("requests" in checked,profile==s.REQUEST_PROFILE)
        for bad in (dict(accepted=True),dict(artifact=True),dict(sender="private"),dict(parent="private"),dict(state="COMPLETED")):
            with self.assertRaises(ValueError):s.validate_v2(dict(data,requests=dict(rows=[dict(row,**bad)],rejected=0)),NOW)

    def test_trace_profile_is_bound_and_old_profile_gets_no_ids(self):
        data=packet()
        row=data["execution"][0]
        row["trace"]=dict(work="abcdef1234567890",receiver="TECH",requires=["current_quotes"],
                          missing=[],cause="UNCONFIRMED")
        for profile in (s.V2_PROFILE,s.TRACE_PROFILE):
            obj=s.request_v2(NOW,RK,profile=profile)
            reply=self.respond(obj,loader=lambda:data)
            checked=s.verify_v2(obj,reply,NOW,SK)
            self.assertEqual("trace" in checked["execution"][0],profile==s.TRACE_PROFILE)
        for bad in ({"cause":"INPUT"},{"work":"private-id"},{"missing":["private"]},{"accepted":True}):
            with self.assertRaises(ValueError):
                s.validate_execution([dict(row,trace={**row["trace"],**bad})],data["base"])

    def test_host_file_diagnostic_never_starts_transport_or_claims_delivery(self):
        base = packet()["base"]
        for age, expected in ((0,"VALID_LOCAL_ONLY"),(900,"VALID_LOCAL_ONLY"),(901,"STALE"),(-1,"FUTURE")):
            with patch.object(backend,"read_status",return_value=base):
                self.assertEqual(backend.check_v1(NOW+age),expected)
        with patch.object(backend,"read_status",return_value=dict(base,accepted=1)):
            self.assertEqual(backend.check_v1(NOW+1000),"UNSAFE_OR_MALFORMED")
        for error, expected in ((FileNotFoundError,"MISSING"),(PermissionError,"ACCESS_DENIED"),
                                (KeyError,"UNSAFE_OR_MALFORMED"),(ValueError,"UNSAFE_OR_MALFORMED")):
            with patch.object(backend,"read_status",side_effect=error("private")):
                self.assertEqual(backend.check_v1(NOW),expected)

    def test_authenticated_v1_failure_stages_no_cache(self):
        url = "https://fixture.invalid:443/internal/v1/qt-chart-lab"
        lab = SimpleNamespace(url=url, ctx=ssl.create_default_context(), rk=RK, sk=SK)
        obj = s.request(NOW, RK)
        base = packet()["base"]
        reply = s.respond(obj, NOW, RK, SK, lambda:base)
        def change(**kw):
            return s.sign({**{k:v for k,v in reply.items() if k!="signature"},**kw},s.key(SK,b"response"))
        with (patch.object(s, "request", return_value=obj), patch.object(s.time, "time", return_value=NOW),
              patch.object(s, "build_opener") as factory):
            response = factory.return_value.open.return_value.__enter__.return_value
            response.geturl.return_value = "https://fixture.invalid:443"+s.PATH
            response.status = 200
            response.read.return_value = s.canon(reply)
            self.assertEqual(s.fetch(lab),base)
            for raw, reason in (
                (b"private", "MALFORMED_RESPONSE"),
                (s.canon(dict(reply,signature="a"*64)), "SIGNATURE_REJECTED"),
                (s.canon(change(nonce="private")), "BINDING_REJECTED"),
                (s.canon(change(checked_at=NOW-1)), "FRESHNESS_REJECTED"),
                (s.canon(change(body=dict(base,generated_at=NOW-901))), "FRESHNESS_REJECTED"),
                (s.canon(change(body=dict(base,order_authorized=True))), "SCHEMA_REJECTED")):
                response.read.return_value=raw
                with self.assertRaisesRegex(s.StatusFailure, "^"+reason+"$"):
                    s.fetch(lab)
            response.geturl.return_value = url
            with self.assertRaisesRegex(s.StatusFailure, "ROUTE_REJECTED"):
                s.fetch(lab)
            factory.reset_mock()
            lab.ctx.check_hostname=False
            with self.assertRaisesRegex(s.StatusFailure, "CONFIG_REJECTED"):
                s.fetch(lab)
            factory.assert_not_called()

    def test_quality_profile_cannot_be_stripped_or_forged(self):
        obj = s.request_v2(NOW, RK, profile=s.V2_PROFILE)
        legacy = {k: v for k, v in obj.items() if k != "profile"}
        bad = s.sign(dict(legacy, profile="UNKNOWN"), s.key_v2(RK, b"request"))
        loader = Mock(return_value=packet())
        for invalid in (legacy, bad, dict(obj,signature="한"*64), s.request_v2(NOW - s.TTL, RK),
                        s.request_v2(NOW + 1, RK), s.request_v2(NOW, SK)):
            with self.assertRaises(ValueError):
                self.respond(invalid, loader=loader)
        loader.assert_not_called()
        reply = self.respond(obj)
        self.assertEqual(s.verify_v2(obj, reply, NOW, SK), packet())
        for invalid in (dict(reply, signature="x"*64), dict(reply, body=dict(packet(), execution=[]))):
            with self.assertRaises(ValueError):
                s.verify_v2(obj, invalid, NOW, SK)
        with self.assertRaises(ValueError):
            s.verify_v2(obj, reply, NOW + s.TTL, SK)
        with self.assertRaises(ValueError):
            self.respond(s.request_v2(NOW, RK))  # never discard a degraded/stale receipt

    def test_current_profile_refuses_unattested_legacy_coverage(self):
        obj = s.request_v2(NOW, RK, profile=s.V2_PROFILE)
        partial = packet()
        del partial["quality"]
        with self.assertRaises(ValueError):
            self.respond(obj, loader=lambda: partial)
        with self.assertRaises(ValueError):
            self.respond(obj)  # failure still consumed the nonce
        del partial["execution"]
        with self.assertRaises(ValueError):
            self.respond(s.request_v2(NOW, RK), loader=lambda: partial)

    def test_office_requests_signed_quality_without_downgrade(self):
        lab = SimpleNamespace(url="https://example.invalid:8443/internal/v1/qt-chart-lab",
                              ctx=ssl.create_default_context(), rk=RK, sk=SK)

        def exchange(request, timeout):
            self.assertEqual(request.full_url, "https://example.invalid:8443" + s.PATH_V2)
            obj = s.decode(request.data)
            self.assertEqual(obj["profile"], s.V2_PROFILE)
            response = MagicMock()
            with response as reply:
                reply.status = 200
                reply.geturl.return_value = request.full_url
                reply.read.return_value = s.canon(self.respond(obj))
            return response

        with patch.object(s, "build_opener") as opener, patch.object(s.time, "time", return_value=NOW):
            opener.return_value.open.side_effect = exchange
            self.assertEqual(s.fetch_v2(lab), packet())
            opener.return_value.open.assert_called_once()

    def test_invalid_state_is_a_contract_failure(self):
        body = packet()
        body["execution"][0]["state"] = []
        with self.assertRaises(ValueError):
            s.validate_v2(body, NOW)

    def test_admission_uses_locked_clock_not_arrival_order(self):
        earlier = s.request_v2(NOW, RK, profile=s.V2_PROFILE)
        later = s.request_v2(NOW + 1, RK, profile=s.V2_PROFILE)

        def clock():
            self.assertTrue(self.guard.lock.locked())
            return NOW + 1

        with patch.object(s.time, "time", side_effect=clock):
            self.respond(later, None)
            self.respond(earlier, None)
        self.assertFalse(self.guard.closed)
        with patch.object(s.time, "time", return_value=NOW), self.assertRaises(ValueError):
            self.respond(s.request_v2(NOW, RK, profile=s.V2_PROFILE), None)
        self.assertTrue(self.guard.closed)

    def test_concurrent_repeat_and_failed_load_admitted_once(self):
        obj = s.request_v2(NOW, RK, profile=s.V2_PROFILE)
        loader = Mock(side_effect=OSError("unavailable"))

        def send(_):
            with self.assertRaises((ValueError, OSError)):
                self.respond(obj, loader=loader)

        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(send, range(24)))
        loader.assert_called_once()
        self.respond(s.request_v2(NOW, RK, profile=s.V2_PROFILE))

    def test_stale_generation_after_partial_publish_is_unavailable(self):
        activity = packet()
        base = activity["base"]
        with patch.object(backend, "read_status", side_effect=[activity, base]):
            self.assertEqual(backend.read_activity(), activity)
        with patch.object(backend, "read_status", side_effect=[activity, dict(base, generated_at=NOW + 1)]):
            with self.assertRaises(ValueError):
                backend.read_activity()

    def test_reader_rejects_deep_oversized_or_noncanonical_json(self):
        deep = b'{"x":' + b"["*1500 + b"]"*1500 + b"}"
        for bad in (deep, b" "*s.MAX + b"{}", b'{"a":1,"a":2}', b"NaN"):
            with self.assertRaises(ValueError):
                s.decode(bad)
        self.assertEqual(s.decode(s.canon(packet())), packet())


if __name__ == "__main__":
    unittest.main()
