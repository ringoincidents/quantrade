"""Synthetic daily archive interoperability in an isolated, networkless container.

Requires the same four Git pins and urllib3 as the offline release job, and
the locally built qt-handoff-worker image. Each pin runs in a fresh Python
process with its own modules. UID 0 is confined to the container, so that the
actual archive readers' ownership checks remain in force. No host archives.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
OFFICE = Path("verification/private-office")
HERE = Path(__file__).resolve()
DAY = "2026-12-07"
AT = datetime(2026, 12, 7, 10, 30, tzinfo=timezone.utc)
FILES = ("broker_daily_work", "broker_archive", "broker_reader", "portfolio_projection",
         "ips_diagnostic", "daily_pull", "price_packet", "reference_assessment",
         "daily_routing", "research_link", "link_transport")


def stage(dest):
    import urllib3
    from qt_release_cross_pin_v1 import PINS, REPORT

    if urllib3.__version__ != "2.8.0":
        raise ValueError("PINNED_URLLIB3_REQUIRED")
    shutil.copytree(Path(urllib3.__file__).parent, dest / "urllib3",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(HERE, dest / HERE.name)
    (dest / "pins.json").write_text(json.dumps(list(PINS)))
    # Existing wire fixture includes extra sentinels to test projection.
    report = {k: v for k, v in REPORT.items() if not k.endswith("_reference")}
    (dest / "fixture.json").write_text(json.dumps(report))
    paths = [OFFICE / (name + ".py") for name in FILES]
    for pin, blob in PINS.items():
        raw = subprocess.check_output(["git", "archive", pin, "quantrade", *paths], cwd=ROOT)
        with tarfile.open(fileobj=io.BytesIO(raw)) as tree:
            tree.extractall(dest / pin, filter="data")
        source = (dest / pin / OFFICE / "daily_pull.py").read_bytes()
        assert hashlib.sha1(b"blob %d\0" % len(source) + source).hexdigest() == blob
    candidate = dest / "candidate"
    package = subprocess.check_output(
        ["git", "ls-files", "-z", "quantrade/*.py"], cwd=ROOT, text=True)
    paths.extend(Path(path) for path in package.split("\0") if path)
    paths.extend(OFFICE / (name + ".py") for name in (
        "test_daily_reference_v2_client", "sop_local_cycle", "test_sop_local_cycle",
        "test_daily_archive"))
    for path in paths:
        if not (ROOT / path).resolve().is_relative_to(ROOT):
            raise ValueError("SOURCE_PATH")
        (candidate / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, candidate / path)


def probe(release, action, root):
    """Run using only the requested version's application code and urllib3."""
    if (HERE.parent != Path("/checks") or not root.resolve().is_relative_to("/tmp")
            or release not in [*json.loads((HERE.parent / "pins.json").read_text()), "candidate"]):
        raise ValueError("ISOLATED_FIXTURES_ONLY")
    source = HERE.parent / release
    sys.path[:0] = [str(source / OFFICE), str(source), str(HERE.parent)]
    import broker_daily_work as reader
    import daily_pull as pull
    from price_packet import LABELS, pack
    from reference_assessment import assessment

    assert Path(reader.__file__).parent == Path(pull.__file__).parent == source / OFFICE
    reader.PUBLIC = root
    if action == "write":
        report = json.loads((HERE.parent / "fixture.json").read_text())
        report["price_reference"] = pack({k: {"state": "VALIDATION_BLOCKED"} for k in LABELS}, AT)
        packet = pull.envelope(report)
        packet["price_reference"]["assessment"] = assessment(report)
        target = root
    elif action == "write-v2":
        from test_daily_reference_v2_client import fixture
        packet = pull.envelope_v2(fixture(), AT)
        target = pull.provision_v2_archive(root)
    elif action == "corrupt":
        try:
            reader.public_today(DAY)
        except ValueError:
            return
        raise AssertionError("corruption accepted")
    else:
        os.environ["QT_DAILY_REFERENCE_V2_ENABLED"] = "0"
        first = reader.public_today(DAY)
        assert first[2]["schema"] == "QT-DAILY-REFERENCE-TRANSFER-v1"
        result = reader.market_assessment(first)
        assert result["facts"]["KRX:005930"]["operating_margin_pct"] == "20.00"
        assert result["verified_daily_cells"] == 0 and result["decision_authorized"] is False
        assert result["order_authorized"] is False
        if release == "candidate":
            assert reader.historical_public_reference(first[1], DAY, AT) == first
            if action == "rollback":
                second_hash = next(pull.archive_root(root, 2).glob("*.json")).stem
                second = reader.historical_public_reference(second_hash, DAY, AT)
                assert second[2]["schema"] == pull.V2_SCHEMA
                assert second[2]["price_partial_reference"]["rows"]["MASSIVE_SPY"]["bars"] == 61
                assert reader.market_assessment(second)["verified_daily_cells"] == 0
                assert reader.public_today(DAY) == first
                os.environ["QT_DAILY_REFERENCE_V2_ENABLED"] = "1"
                assert reader.public_today(DAY) == second
                # The ordinary unprivileged suite skips this exact UID-0 case.
                import unittest
                from test_sop_local_cycle import LocalCycleTest
                case = LocalCycleTest("test_historical_market_lookup_cross_version_without_active_fallback")
                from test_daily_archive import ArchiveTest
                crash = ArchiveTest("test_public_today_after_interrupted_publication_v1_and_v2")
                suite = unittest.TestSuite([case, crash])
                result = unittest.TextTestRunner(verbosity=2).run(suite)
                assert result.testsRun == 2 and result.wasSuccessful() and not result.skipped
                print("QT_ARCHIVE_ROOT_CRASH_READER_PASS", flush=True)
        return
    raw = pull.canonical(packet)
    sha, state = pull.archive(target, raw)
    assert state == "ARCHIVED" and pull.archive(target, raw) == (sha, "ALREADY_PRESENT")
    os.utime(target / (sha + ".json"), (AT.timestamp(), AT.timestamp()))


def snapshot(parent):
    return {p: (p.stat().st_mtime_ns, p.stat().st_mode, hashlib.sha256(p.read_bytes()).digest())
            for p in parent.rglob("*.json")}


def matrix():
    assert os.getuid() == 0 and HERE.parent == Path("/checks")
    pins = json.loads((HERE.parent / "pins.json").read_text())

    def run(version, action, root):
        subprocess.run([sys.executable, "-I", "-B", HERE, "probe", version, action, root],
                       timeout=20, check=True)

    with tempfile.TemporaryDirectory() as temp:
        parent = Path(temp)
        for pin in pins:
            legacy = parent / pin
            legacy.mkdir(mode=0o700)
            run(pin, "write", legacy)
            before = snapshot(parent)
            run("candidate", "read", legacy)
            assert snapshot(parent) == before
        current = parent / "daily-reference"
        current.mkdir(mode=0o700)
        run("candidate", "write", current)
        before = snapshot(parent)
        run("candidate", "write-v2", current)
        after = snapshot(parent)
        assert before.items() <= after.items() and len(after) == len(before) + 1
        for pin in pins:
            run(pin, "read", current)
            assert snapshot(parent) == after
        run("candidate", "rollback", current)
        assert snapshot(parent) == after
        corrupt = parent / "corrupt"
        corrupt.mkdir(mode=0o700)
        original = next(current.glob("*.json"))
        bad = corrupt / original.name
        bad.write_bytes(original.read_bytes() + b" ")
        bad.chmod(0o600)
        os.utime(bad, (AT.timestamp(), AT.timestamp()))
        before = snapshot(parent)
        for release in [*pins, "candidate"]:
            run(release, "corrupt", corrupt)
            assert snapshot(parent) == before
        print("QT_ARCHIVE_CROSS_PIN_PASS", *pins,
              "v1=bidirectional v2_receipts=candidate_only live=false", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("ASSERTIONS_REQUIRED")
    if sys.argv[1:] == ["matrix"]:
        matrix()
    elif sys.argv[1:2] == ["probe"]:
        probe(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
    elif len(sys.argv) == 1:
        with tempfile.TemporaryDirectory(prefix="qt-archive-probe-") as td:
            checks = Path(td) / "checks"
            checks.mkdir()
            stage(checks)
            # Only public source and synthetic fixtures are mounted. The
            # temporary parent remains private on the host.
            for path in [checks, *checks.rglob("*")]:
                path.chmod(0o755 if path.is_dir() else 0o644)
            subprocess.run([
                "docker", "--host=unix:///var/run/docker.sock", "run", "--rm", "--pull", "never",
                "--network", "none", "--user", "0:0", "--read-only", "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges", "--tmpfs", "/tmp:mode=700,size=8m",
                "--mount", f"type=bind,source={checks},target=/checks,readonly",
                "--entrypoint", "python", "qt-handoff-worker", "-I", "-B",
                "/checks/" + HERE.name, "matrix"], check=True, timeout=90)
    else:
        raise SystemExit("usage: python -B scripts/qt_release_cross_pin_archive.py")


if __name__ == "__main__":
    main()
