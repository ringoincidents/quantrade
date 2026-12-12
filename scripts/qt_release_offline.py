"""Run an explicit offline regression suite; no live provider or broker traffic."""
import ipaddress
import socket
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITES = {
    "workbench": "tests/workbench",
    "vault": "research/market_data_vault",
    "sec": "research/market_data_vault",
    "reference": "research/decision_review",
    "macro": "research/qt_mri",
    "duty": "verification/operations-duty",
    "capabilities": "tests/capabilities",
    "institutional": "tests/institutional",
    "valuation": "verification/valuation",
    "counter": "verification/counter-review",
    "office": "verification/private-office",
    "office-public": "verification/private-office",
    "office-local": "verification/private-office",
    "worker": "verification/fundamental-case",
    "office-register": "verification/office-preview",
}

def local_host(host):
    if host is None or host in ("localhost", b"localhost"):
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii")
    try:
        return ipaddress.ip_address(host).is_loopback
    except (ValueError, TypeError):
        return False

def restrict_network():
    # Test harness guard, not a security sandbox; loopback HTTP tests remain usable.
    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
    getaddrinfo = socket.getaddrinfo
    def check(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            if not isinstance(address, tuple) or not local_host(address[0]):
                raise OSError("QT_OFFLINE_NETWORK_BLOCKED")
    def safe_connect(sock, address):
        check(sock, address)
        return connect(sock, address)
    def safe_connect_ex(sock, address):
        check(sock, address)
        return connect_ex(sock, address)
    def safe_getaddrinfo(host, *args, **kwargs):
        if not local_host(host):
            raise OSError("QT_OFFLINE_DNS_BLOCKED")
        return getaddrinfo(host, *args, **kwargs)
    socket.socket.connect = safe_connect
    socket.socket.connect_ex = safe_connect_ex
    socket.getaddrinfo = safe_getaddrinfo

def main():
    if len(sys.argv) != 2 or sys.argv[1] not in SUITES:
        raise SystemExit("Choose a suite: " + ", ".join(SUITES))
    suite = sys.argv[1]
    directory = ROOT / SUITES[suite]
    sys.path.insert(0, str(ROOT))
    if suite in ("office", "office-public", "office-local", "worker"):
        for p in ("verification/private-office", "verification/operations-duty", "research/market_data_vault", "research/qt_mri"):
            sys.path.insert(0, str(ROOT / p))
    restrict_network()
    if suite in ("institutional", "capabilities"):
        # These suites contain free-standing pytest functions as well as unittest cases.
        import pytest
        raise SystemExit(pytest.main(["-q", str(directory)]))
    if suite == "sec":
        tests = unittest.defaultTestLoader.discover(str(directory), pattern="test_sec_edgar.py")
    elif suite == "office-local":
        tests = unittest.defaultTestLoader.discover(str(directory), pattern="test_sop_local_cycle.py")
    elif suite == "office-public":
        # Explicit boundary: broker test remains in full office suite with pinned dependency.
        tests = unittest.TestSuite()
        for path in sorted(directory.glob("test_*.py")):
            if path.name not in {"test_broker_reader.py", "test_sop_local_cycle.py"}:
                tests.addTests(unittest.defaultTestLoader.discover(str(directory), pattern=path.name))
    else:
        tests = unittest.defaultTestLoader.discover(str(directory), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    if result.testsRun == 0 or not result.wasSuccessful():
        raise SystemExit(1)

if __name__ == "__main__":
    main()
