"""Synthetic archive integrity checks, with no production paths or network."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily_pull as pull
from test_daily_reference_v2_client import AT, fixture


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.parent = Path(directory.name)
        self.legacy = self.parent / "daily-reference"
        self.legacy.mkdir(mode=0o700)
        self.owner = os.geteuid()
        self.packet = pull.envelope(pull.legacy_archive_report(fixture()))
        self.body = pull.canonical(self.packet)

    def test_preflight_never_creates_and_rechecks_parent_and_both_roots(self):
        def check():
            return pull.check_v2_layout(self.legacy, owner=self.owner)

        with self.assertRaises(FileNotFoundError):
            check()
        target = pull.archive_root(self.legacy, 2)
        self.assertFalse(target.exists())
        pull.provision_v2_archive(self.legacy, owner=self.owner)
        self.assertEqual(check(), target)
        for path in (self.parent, self.legacy, target):
            path.chmod(0o750)
            with self.assertRaises(ValueError):
                check()
            with self.assertRaises(ValueError):
                pull.provision_v2_archive(self.legacy, owner=self.owner)
            self.assertEqual(path.stat().st_mode & 0o777, 0o750)
            path.chmod(0o700)
        with self.assertRaises(ValueError):
            pull.check_v2_layout(self.legacy, owner=self.owner + 1)
        self.assertEqual(list(self.legacy.iterdir()), [])

    def test_duplicate_writers_are_idempotent_and_mode_drift_is_preserved(self):
        with ThreadPoolExecutor(max_workers=4) as executor:
            receipts = list(executor.map(lambda _: pull.archive(self.legacy, self.body), range(8)))
        sha = pull.digest(self.body)
        self.assertEqual(receipts.count((sha, "ARCHIVED")), 1)
        self.assertEqual(receipts.count((sha, "ALREADY_PRESENT")), 7)
        path = self.legacy / (sha + ".json")
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            pull.archive(self.legacy, self.body)
        self.assertEqual(path.read_bytes(), self.body)
        self.assertEqual(path.stat().st_mode & 0o777, 0o644)

    def test_duplicate_rejects_link_or_collision(self):
        path = self.legacy / (pull.digest(self.body) + ".json")
        other = self.parent / "other"
        other.write_bytes(self.body)
        other.chmod(0o600)
        path.symlink_to(other)
        with self.assertRaises(OSError):
            pull.archive(self.legacy, self.body)
        path.unlink()
        path.hardlink_to(other)
        with self.assertRaises(ValueError):
            pull.archive(self.legacy, self.body)
        path.unlink()
        path.write_bytes(b"corrupt")
        path.chmod(0o600)
        with self.assertRaises(ValueError):
            pull.archive(self.legacy, self.body)
        self.assertEqual(path.read_bytes(), b"corrupt")
        self.assertEqual(other.read_bytes(), self.body)

    def test_interrupted_write_does_not_publish_partial_record(self):
        with patch("daily_pull._publish_noreplace", side_effect=OSError("INTERRUPTED")):
            with self.assertRaises(OSError):
                pull.archive(self.legacy, self.body)
        self.assertEqual(list(self.legacy.iterdir()), [])
        self.assertEqual(pull.archive(self.legacy, self.body)[1], "ARCHIVED")

    def crash_after_publish(self, root, body):
        publish = pull._publish_noreplace
        pid = os.fork()
        if pid == 0:
            def interrupted(directory, temp, name):
                os.utime(temp, (AT.timestamp(), AT.timestamp()), dir_fd=directory)
                publish(directory, temp, name)
                os._exit(73)
            try:
                with patch.object(pull, "_publish_noreplace", interrupted):
                    pull.archive(root, body)
            finally:
                os._exit(74)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), 73)
        path = root / (pull.digest(body) + ".json")
        self.assertEqual(path.stat().st_nlink, 1)
        self.assertEqual(path.read_bytes(), body)
        self.assertFalse(any(p.suffix == ".tmp" for p in root.iterdir()))
        self.assertEqual(pull.archive(root, body), (pull.digest(body), "ALREADY_PRESENT"))
        return path

    def test_process_death_after_atomic_publication_keeps_single_link(self):
        self.crash_after_publish(self.legacy, self.body)
        target = pull.provision_v2_archive(self.legacy, owner=self.owner)
        body = pull.canonical(pull.envelope_v2(fixture(), AT))
        self.crash_after_publish(target, body)

    @unittest.skipUnless(os.getuid() == 0, "production archive reader requires root-owned synthetic files")
    def test_public_today_after_interrupted_publication_v1_and_v2(self):
        import broker_daily_work as reader
        for version in (1, 2):
            root = self.legacy if version == 1 else pull.provision_v2_archive(self.legacy, owner=self.owner)
            body = self.body if version == 1 else pull.canonical(pull.envelope_v2(fixture(), AT))
            path = self.crash_after_publish(root, body)
            with patch.object(reader, "PUBLIC", self.legacy), patch.dict(os.environ, {"QT_DAILY_REFERENCE_V2_ENABLED":str(version-1)}):
                row = reader.public_today(AT.astimezone(reader.a.KST).date().isoformat())
                self.assertEqual(row[1], path.stem)
                # An unrelated hard link must remain a hard failure.
                alias = self.parent / ("unrelated-" + str(version))
                alias.hardlink_to(path)
                try:
                    with self.assertRaises((ValueError, RuntimeError)):
                        reader.public_today(AT.astimezone(reader.a.KST).date().isoformat())
                finally:
                    alias.unlink()

    def test_v1_rejects_authority_bad_schema_or_stale_intake(self):
        self.assertEqual(pull.validate_v1_archive(self.packet, AT), self.packet)
        with self.assertRaises(ValueError):
            pull.validate_v1_archive(self.packet, AT + timedelta(days=2))
        scope = {"decision_authorized": False, "order_authorized": False, "verified_daily_cells": 0}
        price = {**self.packet["price_reference"], "assessment": scope}
        report = {**self.packet, "price_reference": price}
        self.assertEqual(pull.validate_v1_archive(report, AT), report)
        for change in ({"independent_review_verified": True}, {"decision_authorized": True},
                       {"schema": pull.V2_SCHEMA}, {"status": "UNAVAILABLE"},
                       {"fundamental": {"cash_flow_reference": {}}},
                       {"price_reference": {**price, "assessment": {**scope, "order_authorized": True}}},
                       {"price_reference": {**price, "finality_verified": True}}):
            with self.assertRaises(ValueError):
                pull.validate_v1_archive({**report, **change}, AT)


if __name__ == "__main__":
    unittest.main()
