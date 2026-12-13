"""Optional Chromium smoke for the existing Office. Synthetic loopback only.

Requires Python Playwright and Chromium. Use an owner-only temporary root
outside a Git tree. No deployment, provider traffic or real Office sessions.
"""
import argparse
import ssl
from datetime import datetime
import subprocess
import base64
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
for directory in ("", "verification/private-office", "verification/operations-duty",
                  "research/market_data_vault", "research/qt_mri"):
    sys.path.insert(0, str(ROOT / directory))

def chart_session(page, origin, width):
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    page.goto(origin+"/workspace?space=lab")
    page.locator('a[href="/chart-lab"]').first.click()
    page.wait_for_url(origin+"/chart-lab")
    page.locator("#summary").filter(has_text="1200봉").wait_for(state="attached")
    assert page.evaluate("getData().snapshot.mode === 'SYNTHETIC' && getData().order_authorized === false")
    page.locator("#chart canvas").first.wait_for(state="visible")
    page.locator("#frame-select").select_option("W")
    page.locator("#summary").filter(has_text="W / ").wait_for(state="attached")
    state = page.evaluate("[getData().session, getData().state.revision]")
    assert state[1] == 1
    page.reload()
    page.locator("#summary").filter(has_text="W / ").wait_for(state="attached")
    assert page.evaluate("[getData().session, getData().state.revision]") == state
    assert not errors, errors
    print("QT_CHART_BROWSER_PASS", width, "loopback_mtls=true live=false")


def check_width(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), page.url
    for box in page.locator("dialog[open], dialog[open] .sheetbody, .qt-work").all():
        assert box.evaluate("e=>e.scrollWidth<=e.clientWidth+1"), page.url


def navigation(page, origin, width, app, screenshots):
    from playwright.sync_api import expect
    # Travel via the existing rail. All primary actions remain a single tap
    # from their space. Never accept an HTTP error or blank modal as success.
    errors = []
    page.on("pageerror",lambda exc:errors.append(exc))
    for space in ("field","lab","office"):
        page.locator('.rail a[href$="space='+space+'"]').click()
        page.wait_for_url(origin+"/workspace?space="+space)
        expect(page.locator("#qt-connected")).to_have_text("서명 확인" if app.chart_lab else "수신 미확인")
        expect(page.locator("#qt-unknown")).to_have_text("15")
        assert page.locator("details[open]").count()==0
        actions=page.locator(".qt-work a")
        assert 3<=actions.count()<=4
        assert actions.last.bounding_box()["y"]+actions.last.bounding_box()["height"]<=844
        hrefs=page.locator("main a").evaluate_all("links=>links.map(a=>a.href)")
        assert len(hrefs)==len(set(hrefs)),space
        check_width(page)
        if screenshots:
            page.screenshot(path=screenshots/f"{space}-{width}.png", animations="disabled")
        for index in range(actions.count()):
            link=actions.nth(index)
            href=link.get_attribute("href")
            if href=="/chart-lab":
                continue  # chart_session verifies this exact action below
            if href=="/assets/manual":
                with page.expect_response(origin+href) as response:
                    link.click()
                assert response.value.status==200
                page.go_back()
                page.wait_for_url(origin+"/workspace?space=office")
                continue
            with page.expect_response(origin+href) as response:
                link.click()
            assert response.value.status==200,(href,response.value.status)
            dialog=page.locator("#sheet")
            expect(dialog).to_be_visible()
            expect(page.locator("#sheet-body")).not_to_have_text("불러오는 중")
            assert page.locator("#sheet-body").inner_text().strip()
            expect(dialog.locator(".close")).to_be_focused()
            check_width(page)
            if index==0:
                page.go_back()
            elif index==1:
                page.keyboard.press("Escape")
            else:
                dialog.locator(".close").click()
            expect(dialog).not_to_be_visible()
            expect(link).to_be_focused()
        for group in page.locator("details.qt-fold").all():
            group.locator("summary").first.click()
            assert group.get_attribute("open") is not None
            check_width(page)
            group.locator("summary").first.click()
    # Verify a previously visible receipt disappears on a failed refresh.
    if app.chart_lab:
        expect(page.locator("#qt-connected")).to_have_text("서명 확인")
        import sop_status_backend as backend
        record = backend.read_status()
        record.update(report_at=record["generated_at"]-86401)
        record["roles"].update(HQ="BLOCKED",DATA="PARTIAL_REFERENCE")
        with patch.object(backend,"read_status",return_value=record):
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(page.locator("#qt-unknown")).to_have_text("13")
            expect(page.locator("#qt-partial")).to_have_text("1")
            expect(page.locator("#qt-blocked")).to_have_text("1")
            expect(page.locator("#qt-role-HQ")).to_have_text("차단 기록")
            expect(page.locator("#qt-actual-report")).to_contain_text("24시간 초과")
        with patch.object(app,"local_status_result",return_value=(None,"REMOTE_UNAVAILABLE")):
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            expect(page.locator("#qt-connected")).to_have_text("수신 미확인")
            expect(page.locator("#qt-generation")).not_to_contain_text("KST")
            expect(page.locator("#qt-unknown")).to_have_text("15")
            expect(page.locator("#qt-blocked")).to_have_text("—")
            expect(page.locator("#qt-role-HQ")).to_have_text("미확인")
            expect(page.locator("#qt-sop-status")).to_contain_text("REMOTE_UNAVAILABLE")
    assert not errors, errors
    print("QT_NAVIGATION_PASS",width,"primary_taps<=2 back_focus=true synthetic=true")


def browser_test(client=None, *, screenshots=None):
    import server
    import ui_authenticated
    from quantrade.workbench import entry_review, local_report
    from playwright.sync_api import sync_playwright
    origin = "https://fixture.up.railway.app"
    password = secrets.token_urlsafe(40)
    elapsed = [0]
    auth = server.Auth(password, origin, clock=lambda: elapsed[0])
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, QT_ENTRY_REPORT_ENABLED="1"):
        root = Path(tmp)
        doc = local_report.demo()
        quotes = {q["instrument"]:q for q in doc.pop("quotes")}
        def read_close(instrument, session):
            if instrument not in quotes:
                raise TimeoutError("fixture")
            quote = quotes[instrument]
            return dict(payload={"status": "OK", "symbol": instrument.split(":")[1],
                                 "from": session.isoformat(), "close": quote["price"]},
                        adjusted=False, revision=quote["revision"],
                        retrieved_at=datetime.fromisoformat(quote["retrieved_at"]))
        entry_review.run(root, doc, read_close)
        app = ui_authenticated.Server(("127.0.0.1", 0), auth, manual_db=root/"manual.sqlite")
        app.chart_lab = client
        cert, key = root/"fixture.crt", root/"fixture.key"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                        "-days", "1", "-subj", "/CN=fixture.up.railway.app",
                        "-addext", "subjectAltName=DNS:fixture.up.railway.app",
                        "-keyout", key, "-out", cert], check=True, stderr=subprocess.DEVNULL)
        pub = subprocess.check_output(["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"])
        fingerprint = base64.b64encode(hashlib.sha256(pub).digest()).decode()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        app.socket = context.wrap_socket(app.socket, server_side=True)
        thread = threading.Thread(target=app.serve_forever, daemon=True)
        thread.start()

        try:
            with sync_playwright() as tool:
                browser = tool.chromium.launch(executable_path=shutil.which("chromium"), headless=True,
                                               args=["--disable-background-networking", "--no-proxy-server",
                                                     "--ignore-certificate-errors-spki-list="+fingerprint,
                                                     "--host-resolver-rules=MAP fixture.up.railway.app:443 "
                                                     f"127.0.0.1:{app.server_port}, MAP * ~NOTFOUND"])
                for width in (320, 390, 1280):
                    page = browser.new_page(viewport={"width":width,"height":844}, service_workers="block", has_touch=width<800)
                    page.set_default_timeout(8000)
                    page.goto(origin+"/workspace?space=office")
                    page.wait_for_url(origin+"/login")
                    page.fill("#token", password)
                    page.locator("form button").first.click()
                    page.wait_for_url(origin+"/")
                    page.goto(origin+"/workspace?space=office")
                    navigation(page,origin,width,app,screenshots)
                    link = page.get_by_text("종가 검토 보고서", exact=False).first
                    link.click()
                    body = page.locator("#sheet-body")
                    body.get_by_text("종가 검토 · 합성 시험").wait_for()
                    assert all(text in body.inner_text() for text in ("REVIEW", "WAIT", "BLOCKED", "SYNTHETIC/MASSIVE", "종가를 수신하지 못했습니다."))
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    assert body.evaluate("node => node.scrollWidth <= node.clientWidth+1")
                    page.keyboard.press("Escape")
                    page.locator("#sheet").wait_for(state="hidden")
                    if client is not None:
                        chart_session(page, origin, width)
                        page.goto(origin+"/workspace?space=office")
                    elapsed[0] += server.TTL + 1
                    link.click()
                    body.get_by_text("다시 로그인하세요.", exact=False).wait_for()
                    assert "DEMO_A" not in body.inner_text()
                    assert page.locator("#qt-connected").inner_text()=="수신 미확인"
                    assert "세션 만료" in page.locator("#qt-generation").inner_text()
                    body.locator('a[href="/login"]').click()
                    page.wait_for_url(origin+"/login")
                    page.fill("#token", password)
                    page.locator("form button").first.click()
                    page.wait_for_url(origin+"/")
                    page.goto(origin+"/workspace?space=office")
                    page.get_by_text("설정 및 로그아웃",exact=True).click()
                    page.locator('form[action="/logout"] button').click()
                    page.wait_for_url(origin+"/login")
                    assert page.goto(origin+"/workspace/sop-clock").status == 401
                    page.close()
                    print("QT_OFFICE_BROWSER_PASS", width, "fixture_only=true")
                browser.close()
        finally:
            app.shutdown()
            app.server_close()
            thread.join()


def main():
    from qt_release_offline import restrict_network
    restrict_network()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chart-assets", type=Path, nargs="?",
                        const=ROOT/"verification/chart-lab-native",
                        help="Include pinned Chart Lab with an existing index and renderer bundle.")
    parser.add_argument("--screenshots",type=Path,help="Save synthetic workspace viewports only")
    opts = parser.parse_args()
    assets = opts.chart_assets
    if opts.screenshots:
        opts.screenshots.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not __debug__:
        raise RuntimeError("ASSERTIONS_REQUIRED")
    if assets is None:
        return browser_test(screenshots=opts.screenshots)
    for name in ("index.html", "renderer.bundle.js"):
        if not (assets/name).is_file():
            raise ValueError("CHART_BUILD_REQUIRED")
    import qt_release_cross_pin_services as pins
    office_path = list(sys.path)
    exercised = []
    def test_client(client):
        # The running historical backend keeps its own module references.
        # Load the Office from current source, including its storage checks.
        from chart_lab_frontend import RemoteLab
        fixture_client = RemoteLab(client.url, client.ctx, client.rk, client.sk, assets.resolve())
        with patch.object(sys, "path", office_path), patch.dict(sys.modules):
            for name, mod in list(sys.modules.items()):
                if Path(getattr(mod, "__file__", "") or "").is_relative_to(old):
                    sys.modules.pop(name, None)
            browser_test(fixture_client, screenshots=opts.screenshots)
        exercised.append(True)
    with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, QT_SOP_STATUS_V2_ENABLED="0"):
        old = pins.stage(Path(tmp), pins.CHART)
        pins.chart(old, exercise_client=test_client)
    assert exercised == [True]


if __name__ == "__main__":
    main()
