"""Signed SOP status cross-pin checks, using only offline synthetic receipts.

The production pins have v1 only. The three v2 pins are development versions,
not deployed services. No status files, operators or TLS routes are modified.
"""
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE = "verification/private-office/sop_status_transport.py"
sys.path.insert(0, str((ROOT / MODULE).parent))
import qt_release_offline
import sop_status_transport as current

PINS = {
    "04f26fb6868f6200531d64c312188f3cef5b916e": "2d8c989efb07e6876a9bcee4eee4e909efe67038",
    "cf477961bf59717964234d486b466ad6b773f8fc": "2d8c989efb07e6876a9bcee4eee4e909efe67038",
    "c1326507cc4f40a03a5b3e9d139c9dd0155c270b": "9521c54e48cf1298dbd8fa4097fd8b51551a9b1a",
    "b93ecc6838f8377d0c98e67d3e357900b2481d80": "bbcd2bab4186360f4c1c7de59546909f74321d89",
    "fe7236cac3743dd321ac03537140d41b5ffd5177": "043ea9bfd9aeb59c16c4c6d786028ac734257203",
}
NOW = 1_800_000_000
RK, SK = b"a"*32, b"b"*32
BASE = {"schema": current.SCHEMA, "generated_at": NOW, "report_at": None,
        "issuer_count": 0, "required_cells": 0, "reference_cells": 0,
        "roles": {role: "UNAVAILABLE" for role in current.ROLES},
        "attempt_count": 1, "accepted": 0, "order_authorized": False}
LEGACY = {"schema": current.SCHEMA_V2, "base": BASE,
          "attempts": [{"role": "DATA", "state": "BLOCKED", "checked_at": NOW}]}
QUALITY = {"attempts_rejected": 0, "execution_rejected": 0, "report_rejected": False}
CURRENT = dict(LEGACY, quality=QUALITY)


def load_checked(directory, pin, blob):
    ref = pin + ":" + MODULE
    actual = subprocess.check_output(["git", "rev-parse", ref], cwd=ROOT, text=True).strip()
    if actual != blob:
        raise ValueError("SOP_HISTORICAL_SOURCE_MISMATCH")
    source = Path(directory) / (pin + ".py")
    source.write_bytes(subprocess.check_output(["git", "show", ref], cwd=ROOT))
    spec = importlib.util.spec_from_file_location("sop_" + pin, source)
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    return old


class CrossPinSOP(unittest.TestCase):
    def check_v1(self, old):
        self.assertEqual(current.PATH, old.PATH)
        for client, server in ((old, current), (current, old)):
            request = client.request(NOW, RK)
            reply = server.respond(request, NOW, RK, SK, lambda: BASE)
            self.assertEqual(client.verify(request, reply, NOW, SK), BASE)
            with self.assertRaises(ValueError):
                client.verify(request, reply, NOW + current.TTL, SK)
            with self.assertRaises(ValueError):
                server.respond(request, NOW, SK, RK, lambda: BASE)

    def check_v2(self, old):
        self.assertEqual(current.PATH_V2, old.PATH_V2)
        guard = current.ReplayGuard(NOW - 1)
        request = old.request_v2(NOW, RK)
        reply = current.respond_v2(request, NOW, RK, SK, lambda: CURRENT, replay_guard=guard)
        self.assertEqual(old.verify_v2(request, reply, NOW, SK), LEGACY)
        # No previously valid signature permits re-reading after a failure.
        with self.assertRaises(ValueError):
            current.respond_v2(request, NOW, RK, SK, lambda: CURRENT, replay_guard=guard)
        stale = {"role": "DATA", "state": "END_UNCONFIRMED_STALE",
                 "started_at": NOW - 901, "ended_at": None}
        for body in (dict(CURRENT, execution=[stale]),
                     dict(CURRENT, attempts=[], quality=dict(QUALITY, attempts_rejected=1))):
            with self.assertRaises(ValueError):
                current.respond_v2(old.request_v2(NOW, RK), NOW, RK, SK,
                                   lambda: body, replay_guard=guard)
        # Old servers cannot promise the extended contract. They must reject
        # the signed profile; new Office falls back only to signed v1.
        extended = current.request_v2(NOW, RK, profile=current.V2_PROFILE)
        options = {"replay_guard": old.ReplayGuard(NOW - 1)} if hasattr(old, "ReplayGuard") else {}
        with self.assertRaises(ValueError):
            old.respond_v2(extended, NOW, RK, SK, lambda: LEGACY, **options)
        # The original wire contract remains readable for the stated subset.
        legacy_request = current.request_v2(NOW, RK)
        reply = old.respond_v2(legacy_request, NOW, RK, SK, lambda: LEGACY, **options)
        self.assertEqual(current.verify_v2(legacy_request, reply, NOW, SK), LEGACY)

    def test_signed_cross_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            for pin, blob in PINS.items():
                with self.subTest(pin=pin):
                    old = load_checked(directory, pin, blob)
                    self.check_v1(old)
                    if hasattr(old, "PATH_V2"):
                        self.check_v2(old)
                    print("QT_SOP_CROSS_PIN_PASS", pin, blob, flush=True)


if __name__ == "__main__":
    qt_release_offline.restrict_network()
    unittest.main()
