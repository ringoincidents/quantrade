"""Real loopback transports over synthetic data. Never read a service config.

Run each historical dependency set with its own sys.path. The only historical
files used here are the exact Git objects in the reviewed release inventory.
"""
import http.client
import io
import ssl
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import time
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve()
OFFICE = "cf477961bf59717964234d486b466ad6b773f8fc"
BACKEND = "04f26fb6868f6200531d64c312188f3cef5b916e"
CHART = "cb5ee2e50c670928af9d657f9dbb37680c81b175"
BLOBS = {
    "private-office/chart_lab_remote.py": "40209e3d446536abc30f22245e69a89c7272380e",
    "private-office/chart_lab_office.py": "641ff1bd63fb46765e18b4caec07af2689e4ff68",
    "private-office/storage_layout.py": "792a1c3956609661245817b555067df32d1d490d",
    "operations-duty/command_contract.py": "4965d2232a1e3295aa459efd5dc88a76e3ba7805",
}
KEY = "offline_" + "a" * 56


def stage(parent, pin):
    dest = parent / pin
    dest.mkdir()
    raw = subprocess.check_output(["git", "archive", pin, "verification", "quantrade",
                                   "research/market_data_vault", "research/qt_mri"], cwd=ROOT)
    with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
        archive.extractall(dest, filter="data")
    return dest


def paths(root):
    sys.path[:0] = [str(root / p) for p in (
        "verification/private-office", "verification/fundamental-case", "verification/operations-duty",
        "research/market_data_vault", "research/qt_mri", "")]


def worker():
    from test_research_handoff import fixture, Lifecycle, Server, Work
    work = Work()
    work.lifecycle = Lifecycle(launch=lambda target: target())
    work.refresh_price = lambda: False
    work.collect = fixture
    with Server(("127.0.0.1", 0), KEY, work) as server:
        print(server.server_port, flush=True)
        server.serve_forever()


def office(port):
    import research_link as link

    def connection(*args, **kwargs):
        return http.client.HTTPConnection("127.0.0.1", port, timeout=4)

    report = link.fetch(KEY, connection_factory=connection)
    assert report["handoff"] == "AUTHENTICATED_INTERNAL_REPORT"
    assert report["workflow"]["state"] == "REVIEW_BLOCKED" and report["trade_authority"] is False
    assert link.fetch("x"*64, connection_factory=connection)["state"] == "WORKER_PENDING_OR_REJECTED"

    def get(stamp, nonce):
        headers = {"X-QT-Time": stamp, "X-QT-Nonce": nonce,
                   "X-QT-Signature": link.mac(link.key_bytes(KEY), link.request_message(stamp, nonce))}
        c = connection()
        try:
            c.request("GET", link.PATH, headers=headers)
            res = c.getresponse()
            res.read()
            return res.status
        finally:
            c.close()

    stamp = str(int(time.time()))
    assert get(stamp, "d"*32) == 200
    assert get(stamp, "d"*32) == 403
    assert get(str(int(stamp)-120), "f"*32) == 403

    class Tamper(http.client.HTTPConnection):
        def getresponse(self):
            response = super().getresponse()
            read = response.read
            response.read = lambda n: read(n) + b" "
            return response
    wrong = link.fetch(KEY, connection_factory=lambda *a, **k: Tamper("127.0.0.1", port, timeout=4))
    assert wrong["state"] == "INVALID_RESPONSE_AUTH"


def installed_handler(backend, remote, chart_lab_office, storage_layout, command_contract, endpoint):
    """Capture the actual nested v1 handler from the old main in an isolated child.

    The fixture owns its DB and loopback socket. No host paths or credentials.
    """
    listener = MagicMock()
    listener.__enter__.return_value = listener
    env = {"QT_CHART_LAB_"+k: "fixture" for k in ("DB", "REQUEST_KEY_FILE", "RESPONSE_KEY_FILE",
                                                 "CA_FILE", "CERT_FILE", "TLS_KEY_FILE")}
    env.update(QT_CHART_LAB_BACKEND_ENABLED="1", QT_CHART_LAB_BIND="127.0.0.1", QT_CHART_LAB_PORT="0")
    with (patch.dict(os.environ, env), patch.object(sys, "path", sys.path.copy()),
          patch.object(backend.os, "umask"), patch.object(storage_layout, "runtime_gate"),
          patch.object(command_contract, "read_key", side_effect=[endpoint.rk, endpoint.sk]),
          patch.object(chart_lab_office, "Lab", return_value=endpoint.lab),
          patch.object(remote, "make_server", return_value=listener)):
        backend.main()
    listener.serve_forever.assert_called_once()
    return listener.RequestHandlerClass


def chart(old, *, exercise_client=None, legacy=False):
    import sop_status_backend as backend
    import chart_lab_frontend as frontend
    import sop_status_transport as transport
    paths(old)
    import chart_lab_remote as remote
    import chart_lab_office
    import storage_layout
    import command_contract
    from test_chart_lab_remote import RemoteTests
    import unittest
    for mod in (remote, chart_lab_office, storage_layout, command_contract):
        assert Path(mod.__file__).is_relative_to(old)
    # Reuse historical TLS fixture, substituting the actual Office client and
    # current backend handler. Test endpoint recovery, wrong keys and missing
    # client certificates. Only the status-file source is synthetic.
    original = remote.make_server
    servers = []

    def server(*args):
        result = original(*args)
        servers.append(result)
        result.RequestHandlerClass = (installed_handler(backend, remote, chart_lab_office,
            storage_layout, command_contract, args[1]) if legacy else backend.status_handler(remote))
        return result

    def status():
        return {"schema": transport.SCHEMA, "generated_at": int(time.time()), "report_at": None,
                "issuer_count": 0, "reference_cells": 0, "required_cells": 0,
                "roles": dict.fromkeys(transport.ROLES, "UNAVAILABLE"), "attempt_count": 0,
                "accepted": 0, "order_authorized": False}

    class Client(frontend.RemoteLab):
        def execute(self, op, body):
            data = super().execute(op, body)
            if op == "new":
                assert transport.fetch(self)["order_authorized"] is False
                # Same route, good keys and still-current file. A closed Chart
                # gate or stale file gives the same opaque 503 at the client.
                for mock in (patch.object(servers[0].endpoint.lab, "ready", return_value=False),
                             patch.object(backend, "read_status", return_value=dict(status(), generated_at=1))):
                    with mock:
                        try:
                            transport.fetch(self)
                        except HTTPError as exc:
                            assert exc.code == 503
                        else:
                            raise AssertionError("BLOCKED_STATUS_SERVED")
                assert transport.fetch(self)["order_authorized"] is False
                if not legacy:
                    try:
                        transport.fetch_v2(self)
                    except HTTPError as exc:
                        assert exc.code == 404
                    else:
                        raise AssertionError("V2_FLAG_OFF")
                if exercise_client is not None:
                    exercise_client(self)
            return data

    fixture = sys.modules["test_chart_lab_remote"]
    with patch.object(fixture, "RemoteLab", Client), patch.object(fixture, "make_server", server), \
         patch.object(fixture, "RemoteUnavailable", frontend.RemoteUnavailable), patch.object(backend, "read_status", status):
        result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(RemoteTests))
        assert result.wasSuccessful() and result.testsRun >= 2


def command(mode, root, *args):
    return [sys.executable, "-I", "-B", "-S", str(HERE), mode, str(root), *map(str, args)]


def main():
    if not __debug__:
        raise RuntimeError("ASSERTIONS_REQUIRED")
    if len(sys.argv) > 1:
        sys.path.insert(0, str(ROOT / "scripts"))
        from qt_release_offline import restrict_network
        restrict_network()
        paths(Path(sys.argv[2]))
        if sys.argv[1] == "worker":
            worker()
        elif sys.argv[1] == "office":
            office(int(sys.argv[3]))
        elif sys.argv[1] == "chart":
            chart(Path(sys.argv[3]))
        elif sys.argv[1] == "installed":
            # Office client and backend use an identical transport blob.
            installed = Path(sys.argv[4])/"verification/private-office"
            import sop_status_transport
            sys.path.insert(0, str(installed))
            import sop_status_backend
            sys.path.pop(0)
            assert Path(sop_status_backend.__file__).is_relative_to(installed)
            assert Path(sop_status_transport.__file__).is_relative_to(Path(sys.argv[2]))
            chart(Path(sys.argv[3]), legacy=True)
        elif sys.argv[1] == "publisher":
            import sop_status_publish, sop_due_runner, sop_local_cycle, sop_execution
            from quantrade.institutional.service import InstitutionalKernel
            assert "broker_reader" not in sys.modules and "urllib3" not in sys.modules
        else:
            raise ValueError("UNKNOWN_CHECK")
        return
    with tempfile.TemporaryDirectory() as td:
        env = {"PATH": os.environ["PATH"], "HOME": td, "TZ": "UTC"}
        directory = Path(td)
        old = stage(directory, OFFICE)
        for producer, consumer in [(old, ROOT), (ROOT, old)]:
            with subprocess.Popen(command("worker", producer), cwd=td, env=env,
                                  stdout=subprocess.PIPE, text=True) as proc:
                try:
                    port = int(proc.stdout.readline().strip())
                    subprocess.run(command("office", consumer, port), cwd=td, env=env, check=True, timeout=25)
                finally:
                    proc.terminate()
                    proc.wait(timeout=5)
            print("QT_WORKER_OFFICE_PASS", "old_to_new" if producer == old else "new_to_old", OFFICE)
        subprocess.run(command("publisher", ROOT), cwd=td, env=env, check=True, timeout=20)
        print("QT_PUBLISHER_STDLIB_PASS")
        for path, expected in BLOBS.items():
            blob = subprocess.check_output(["git", "rev-parse", CHART + ":verification/" + path],
                                           cwd=ROOT, text=True).strip()
            assert blob == expected
        modules = stage(directory, CHART)
        installed = stage(directory, BACKEND)
        assert (installed/"verification/private-office/sop_status_transport.py").read_bytes() == (
            old/"verification/private-office/sop_status_transport.py").read_bytes()
        subprocess.run(command("installed", old, modules, installed), cwd=td, env=env, check=True, timeout=40)
        print("QT_INSTALLED_STATUS_MTLS_PASS", OFFICE, BACKEND, "mock_storage=true live=false")
        subprocess.run(command("chart", ROOT, modules),
                       cwd=td, env=env, check=True, timeout=40)
        print("QT_CHART_LOOPBACK_MTLS_PASS", CHART, "live=false")


if __name__ == "__main__":
    main()
