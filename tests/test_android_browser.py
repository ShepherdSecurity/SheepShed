"""The Android link in the menu, and the page inside a pretend Capacitor app. Uses test_browser's real browser."""
import pytest

pytest.importorskip("playwright.sync_api")

from logic import auth_rules as r  # noqa: E402
from tests.test_browser import TESTER, ai, browser, camera, fits, open_page, site  # noqa: E402, F401


FAKE_APP = """
window.calls = [];
window.Capacitor = {isNativePlatform: () => true, Plugins: {
  App: {getInfo: async () => ({version: '1.0.0'}), exitApp: () => calls.push('exit'), addListener: (n, f) => { window.back = f; }},
  NativeSignIn: {signIn: async o => { calls.push(o); return {code: 'made-up'}; }}}};
"""


def apk(tmp_path, version):
    folder = tmp_path / "data" / "android"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SheepShed.apk").write_bytes(b"apk")
    (folder / "version.json").write_text('{"version":"%s","code":1}' % version)


def test_browser_offers_the_android_app_only_once_it_exists(site, browser, tmp_path):
    page, problems = open_page(site, browser, 412)
    page.click("#menu-button")
    assert page.locator("#sheet a.link").count() == 0
    apk(tmp_path, "1.0.0")
    page.reload()
    page.wait_for_load_state("networkidle")
    page.click("#menu-button")
    assert page.inner_text("#sheet a.link") == "Get the Android app" and fits(page)
    assert problems == []


def test_in_the_app_update_back_and_native_sign_in(site, browser, tmp_path):
    apk(tmp_path, "1.0.10")
    ctx = browser.new_context(viewport={"width": 412, "height": 860})
    ctx.add_init_script(FAKE_APP)
    ctx.add_cookies([{"name": r.SESSION_COOKIE, "value": r.sign_session(TESTER, "s3"), "url": site}])
    page = ctx.new_page()
    page.route("**/*", lambda x: x.continue_() if x.request.url.startswith(site) else x.abort())
    page.goto(site)
    page.wait_for_selector("#toast >> text=Update available")
    page.click("#menu-button")
    assert page.inner_text("#sheet a.link") == "Update available"
    page.evaluate("back({canGoBack: true})")
    page.wait_for_selector("#sheet", state="hidden")
    page.evaluate("back({canGoBack: false})")
    assert page.evaluate("calls") == ["exit"]

    ctx.clear_cookies()
    page.goto(site + "/auth/login")
    page.route("**/auth/exchange", lambda x: x.fulfill(status=403, json={"detail": "Not on the list."}))
    with page.expect_request("**/auth/exchange") as sent:
        page.click("#go")
    assert sent.value.post_data_json == {"code": "made-up", "source": "android"}
    assert page.evaluate("calls[0].serverClientId") == "cid"
    page.wait_for_selector("#err >> text=Not on the list.")
    ctx.close()
