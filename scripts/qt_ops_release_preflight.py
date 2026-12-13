"""Offline R3 visibility-wave checks. No host access, writes or release authority.

Use digest-only synthetic records. An operator must independently bind each opaque
ID to a physical object and keep original bytes, ownership, absent markers,
service/deployment IDs and the reviewed manifest digest in private storage.
Never supply config bytes, environment dumps, paths or credentials here.
"""
import hashlib
import json
import re
import unittest
from itertools import groupby

# ExecStart and ExecStartPost have distinct pins but share qt-sop-local.service.
# Count each physical file once even if changing it affects both commands.
OWNERS = {
    "sop-local": ("sop-runner", "status-publisher"),
    "chart-backend": ("chart-backend",),
    "office": ("office",),
}
COMPONENTS = tuple(component for group in OWNERS.values() for component in group)
FLAGS = {
    "sop-runner": ("QT_SOP_EXECUTION_ENABLED", "QT_RESEARCH_HANDOFF_REFERENCE_ENABLED", "QT_DAILY_REFERENCE_V2_ENABLED"),
    "status-publisher": ("QT_SOP_STATUS_V2_ENABLED", "QT_SOP_REPORT_SUMMARY_ENABLED", "QT_SOP_EXECUTION_ENABLED"),
    "chart-backend": ("QT_SOP_STATUS_V2_ENABLED",),
    "office": ("QT_ENTRY_REPORT_ENABLED", "QT_SOP_STATUS_V2_ENABLED", "QT_SOP_REPORT_SUMMARY_ENABLED", "QT_SOP_EXECUTION_ENABLED", "QT_DAILY_REFERENCE_V2_ENABLED"),
    "daily-pull": ("QT_DAILY_REFERENCE_V2_ENABLED",),
    "daily-work": ("QT_DAILY_REFERENCE_V2_ENABLED",),
    "worker": ("QT_DART_SHARE_REFERENCE_ENABLED",),
}
SHA = re.compile(r"[0-9a-f]{40}")
SHA256 = re.compile(r"[0-9a-f]{64}")
DROPIN = re.compile(r"dropin-[0-9]{3}")


def require(ok, code):
    if not ok:
        raise ValueError(code)


def preflight_flags(observed, *, activation=False, report=False, execution=False):
    require(all(type(x) is bool for x in (activation, report, execution)), "FLAG_MODE")
    require(activation or not (report or execution), "FLAG_DEPENDENCY")
    require(type(observed) is dict and observed.keys() == FLAGS.keys(), "FLAG_OWNER_SCOPE")
    wanted = {owner: dict.fromkeys(names, False) for owner, names in FLAGS.items()}
    for owner in ("status-publisher", "chart-backend", "office"):
        wanted[owner]["QT_SOP_STATUS_V2_ENABLED"] = activation
    for owner in ("status-publisher", "office"):
        wanted[owner]["QT_SOP_REPORT_SUMMARY_ENABLED"] = report
    for owner in ("sop-runner", "status-publisher", "office"):
        wanted[owner]["QT_SOP_EXECUTION_ENABLED"] = execution
    for owner, names in FLAGS.items():
        require(type(observed[owner]) is dict and set(observed[owner]) == set(names), "FLAG_INVENTORY")
        require(all(type(v) is bool for v in observed[owner].values()), "FLAG_TYPE")
        require(observed[owner] == wanted[owner], "FLAG_MISMATCH")
    return {"flags_match": True, "deployment_authorized": False}


def _check_pins(pins):
    require(type(pins) is dict and set(pins) == set(COMPONENTS), "COMPONENT_SCOPE")
    require(all(type(v) is str and SHA.fullmatch(v) for v in pins.values()), "PIN")


def _check_inventory(snapshot):
    require(type(snapshot) is dict and snapshot.keys() == OWNERS.keys(), "OWNER_SCOPE")
    for owner, records in snapshot.items():
        require(type(records) is dict, "CONFIG_SCOPE")
        # Stable guards are compared as well. A changed proxy, service ID or
        # settings digest is outside this wave, even during partial rollback.
        if owner == "office":
            require(set(records) == {"service", "settings", "deployment"}, "CONFIG_SCOPE")
        else:
            required = {"unit", "proxy"} if owner == "chart-backend" else {"unit", "timer"}
            require(required <= records.keys(), "CONFIG_SCOPE")
            require(all(type(k) is str and DROPIN.fullmatch(k)
                        for k in records.keys() - required), "CONFIG_ID")
        for key, value in records.items():
            if value is None and DROPIN.fullmatch(key):
                continue  # Explicitly absent, never an unreadable file.
            require(type(value) is str and SHA256.fullmatch(value), "CONFIG_DIGEST")


def plan(before, after, old_pins, new_pin, *, flags, order, targets=None):
    """Bind the exact flags-off wave and ordered physical changes.

    order is an operator-reviewed list of [owner, object] pairs, including
    Office deployment when targeted. A separately reviewed subset may pin
    fewer components, but always compare all four components for drift.
    """
    preflight_flags(flags)
    _check_pins(old_pins)
    require(type(new_pin) is str and SHA.fullmatch(new_pin), "PIN")
    if targets is None:
        targets = list(COMPONENTS)
    require(type(targets) is list and targets and all(x in COMPONENTS for x in targets)
            and len(set(targets)) == len(targets), "TARGET_SCOPE")
    require(all(old_pins[x] != new_pin for x in targets), "UNCHANGED_PIN")
    _check_inventory(before)
    _check_inventory(after)
    changes = set()
    for owner, components in OWNERS.items():
        require(before[owner].keys() == after[owner].keys(), "CONFIG_SCOPE")
        changed = {key for key in before[owner] if before[owner][key] != after[owner][key]}
        require(bool(changed) == any(x in targets for x in components), "CHANGE_SCOPE")
        for key in changed:
            require(key in {"unit", "deployment"} or DROPIN.fullmatch(key), "PROTECTED_SETTING")
            require(after[owner][key] is not None, "REMOVAL")
            changes.add((owner, key))
    require(type(order) is list and len(order) == len(changes)
            and all(type(pair) is list and len(pair) == 2 and all(type(x) is str for x in pair)
                    for pair in order)
            and {tuple(pair) for pair in order} == changes, "ORDER_SCOPE")
    # One service at a time. Its files must be adjacent in the reviewed order.
    groups = [owner for owner, _ in groupby(pair[0] for pair in order)]
    require(len(groups) == len(set(groups)), "INTERLEAVED_SERVICES")
    return {
        "before": {k: dict(v) for k, v in before.items()},
        "after": {k: dict(v) for k, v in after.items()},
        "old_pins": dict(old_pins),
        "new_pin": new_pin,
        "targets": sorted(targets),
        "order": [pair.copy() for pair in order],
        "deployment_authorized": False,
    }


def plan_digest(planned):
    """Bind to a separately retained digest. This hash grants no approval."""
    encoded = json.dumps(planned, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def rollback(current, planned, applied, *, current_pins, flags, reviewed_sha256):
    """Return only reverse-order object IDs and expected original digests.

    applied is the recorded prefix of attempted changes, including an interrupted
    final attempt. A known NEW object outside that prefix blocks all suggestions.
    A reverted file may still have a NEW process, so report pin drift separately.
    """
    preflight_flags(flags)
    _check_inventory(current)
    _check_pins(current_pins)
    require(type(planned) is dict and set(planned) == {
        "before", "after", "old_pins", "new_pin", "order", "targets", "deployment_authorized"
    } and planned["deployment_authorized"] is False and planned["targets"] is not None, "PLAN_SCOPE")
    # Revalidate the entire input, including IDs, before emitting any fields.
    checked = plan(planned["before"], planned["after"], planned["old_pins"],
                   planned["new_pin"], flags=flags, order=planned["order"], targets=planned["targets"])
    require(plan_digest(checked) == reviewed_sha256, "PLAN_INTEGRITY")
    require(type(applied) is list and applied == checked["order"][:len(applied)], "APPLIED_ORDER")
    attempted = {tuple(pair) for pair in applied}
    pending = set()
    pins_to_restore = {}
    for owner, components in OWNERS.items():
        old, new = checked["before"][owner], checked["after"][owner]
        require(current[owner].keys() == old.keys(), "CONFIG_SCOPE")
        for key, live in current[owner].items():
            if live != old[key]:
                require(live == new[key] and (owner, key) in attempted, "UNKNOWN_OR_UNRECORDED_CHANGE")
                pending.add((owner, key))
        for component in components:
            if current_pins[component] != checked["old_pins"][component]:
                require(component in checked["targets"] and current_pins[component] == checked["new_pin"]
                        and any(o == owner for o, _ in attempted), "UNKNOWN_OR_UNRECORDED_PIN")
                pins_to_restore[component] = checked["old_pins"][component]
    return {
        "restore": [(o, k, checked["before"][o][k]) for o, k in reversed(applied) if (o, k) in pending],
        "pins_to_restore": pins_to_restore,
        "deployment_authorized": False,
        "actual_rollback": False,
    }


class Tests(unittest.TestCase):
    def setUp(self):
        self.flags = {owner: dict.fromkeys(names, False) for owner, names in FLAGS.items()}
        # Synthetic placeholders only. No live unit bytes or deployment IDs.
        self.old_pins = {component: str(i) * 40 for i, component in enumerate(COMPONENTS, 1)}
        self.new_pin = "a" * 40
        self.old = {
            "sop-local": {"unit": "1" * 64, "timer": "2" * 64, "dropin-001": None},
            "chart-backend": {"unit": "3" * 64, "proxy": "4" * 64},
            "office": {"service": "5" * 64, "settings": "6" * 64, "deployment": "7" * 64},
        }
        self.new = {k: dict(v) for k, v in self.old.items()}
        self.order = [["sop-local", "unit"], ["sop-local", "dropin-001"],
                      ["chart-backend", "unit"], ["office", "deployment"]]
        for i, (owner, key) in enumerate(self.order):
            self.new[owner][key] = "abcd"[i] * 64
        self.planned = self.build()
        self.reviewed = plan_digest(self.planned)
        self.pins = dict(self.old_pins)
        self.live = {k: dict(v) for k, v in self.old.items()}

    def build(self):
        return plan(self.old, self.new, self.old_pins, self.new_pin, flags=self.flags, order=self.order)

    def classify(self, applied):
        return rollback(self.live, self.planned, applied, current_pins=self.pins,
                        flags=self.flags, reviewed_sha256=self.reviewed)

    def test_interruption_after_each_step_and_partial_restore(self):
        for i, (owner, key) in enumerate(self.order, 1):
            applied = self.order[:i]
            self.live[owner][key] = self.new[owner][key]
            result = self.classify(applied)
            self.assertEqual(result["restore"], [(o, k, self.old[o][k]) for o, k in reversed(applied)])
            self.assertFalse(result["deployment_authorized"])
            self.assertFalse(result["actual_rollback"])
        for owner, key, original in result["restore"]:
            self.live[owner][key] = original
            self.assertNotIn((owner, key, original), self.classify(self.order)["restore"])
        self.assertEqual(self.live, self.old)
        self.assertEqual(self.classify([])["restore"], [])

    def test_ignored_publisher_or_stale_runtime_is_distinct(self):
        self.pins["status-publisher"] = self.new_pin
        with self.assertRaisesRegex(ValueError, "UNRECORDED_PIN"):
            self.classify([])
        result = self.classify(self.order[:2])
        self.assertEqual(result["restore"], [])
        self.assertEqual(result["pins_to_restore"], {"status-publisher": self.old_pins["status-publisher"]})
        self.pins["office"] = "f" * 40
        with self.assertRaisesRegex(ValueError, "UNKNOWN_OR_UNRECORDED_PIN"):
            self.classify(self.order)

    def test_unknown_and_unrecorded(self):
        self.live["sop-local"]["unit"] = self.new["sop-local"]["unit"]
        for value in ("f" * 64, self.new["office"]["deployment"]):
            self.live["office"]["deployment"] = value
            with self.assertRaisesRegex(ValueError, "UNKNOWN_OR_UNRECORDED_CHANGE"):
                self.classify(self.order[:1])
        with self.assertRaisesRegex(ValueError, "APPLIED_ORDER"):
            self.classify(self.order[::-1])

    def test_publisher_only_does_not_cover_runner_or_other_services(self):
        subset = {k: dict(v) for k, v in self.old.items()}
        subset["sop-local"]["dropin-001"] = self.new["sop-local"]["dropin-001"]
        order = [["sop-local", "dropin-001"]]
        self.planned = plan(self.old, subset, self.old_pins, self.new_pin, flags=self.flags,
                            order=order, targets=["status-publisher"])
        self.reviewed = plan_digest(self.planned)
        self.live = subset
        self.pins["status-publisher"] = self.new_pin
        self.assertEqual(self.classify(order)["restore"], [("sop-local", "dropin-001", None)])
        self.pins["sop-runner"] = self.new_pin
        with self.assertRaisesRegex(ValueError, "UNKNOWN_OR_UNRECORDED_PIN"):
            self.classify(order)
        with self.assertRaisesRegex(ValueError, "CHANGE_SCOPE"):
            plan(self.old, self.new, self.old_pins, self.new_pin, flags=self.flags,
                 order=self.order, targets=["status-publisher"])
        with self.assertRaisesRegex(ValueError, "TARGET_SCOPE"):
            plan(self.old, self.new, self.old_pins, self.new_pin, flags=self.flags,
                 order=self.order, targets=["worker"])

    def test_digest_only_and_no_arbitrary_ids(self):
        for value in (b"DO_NOT_EXPORT", "DO_NOT_EXPORT", "", "a" * 63, None):
            self.old["office"]["service"] = value
            with self.assertRaisesRegex(ValueError, "^CONFIG_DIGEST$"):
                self.build()
        self.old["office"]["service"] = "5" * 64
        self.old["sop-local"]["DO_NOT_EXPORT"] = None
        with self.assertRaisesRegex(ValueError, "^CONFIG_ID$"):
            self.build()

    def test_bound_scope_and_tampering(self):
        for owner, key in (("sop-local", "timer"), ("chart-backend", "proxy"), ("office", "settings")):
            self.new[owner][key] = "e" * 64
            with self.assertRaisesRegex(ValueError, "PROTECTED_SETTING"):
                self.build()
            self.new[owner][key] = self.old[owner][key]
        self.planned["old_pins"]["office"] = "f" * 40
        with self.assertRaisesRegex(ValueError, "PLAN_INTEGRITY"):
            self.classify(self.order)
        self.order[1], self.order[2] = self.order[2], self.order[1]
        with self.assertRaisesRegex(ValueError, "INTERLEAVED_SERVICES"):
            self.build()
        self.order.pop()
        with self.assertRaisesRegex(ValueError, "ORDER_SCOPE"):
            self.build()
        self.old["worker"] = {}
        with self.assertRaisesRegex(ValueError, "OWNER_SCOPE"):
            self.build()

    def test_flags(self):
        self.assertFalse(preflight_flags(self.flags)["deployment_authorized"])
        self.flags["office"]["QT_SOP_STATUS_V2_ENABLED"] = True
        with self.assertRaisesRegex(ValueError, "FLAG_MISMATCH"):
            preflight_flags(self.flags, activation=True)
        for owner in ("status-publisher", "chart-backend"):
            self.flags[owner]["QT_SOP_STATUS_V2_ENABLED"] = True
        self.assertTrue(preflight_flags(self.flags, activation=True)["flags_match"])
        for operation in (self.build, lambda: self.classify([])):
            with self.assertRaisesRegex(ValueError, "FLAG_MISMATCH"):
                operation()
        self.flags["worker"]["QT_DART_SHARE_REFERENCE_ENABLED"] = True
        with self.assertRaisesRegex(ValueError, "FLAG_MISMATCH"):
            preflight_flags(self.flags, activation=True)


if __name__ == "__main__":
    unittest.main()
