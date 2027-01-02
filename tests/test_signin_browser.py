"""The sign-in page in a real browser with a fake Google and a fake app: every failed try says so."""
import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser import ai, browser, camera, site  # noqa: E402, F401

UNFINISHED = "Sign-in didn't finish. Try again."
BLOCKED = "Your browser blocked the Google window. Allow pop-ups for this site and try again."

FAKE_GOOGLE = """
window.tries = 0;
window.google = {accounts: {oauth2: {initCodeClient: o => ({requestCode: () => { window.tries++; window.google_ = o; }})}}};
"""
FAKE_APP = """
window.tries = 0;
window.Capacitor = {isNativePlatform: () => true, Plugins: {NativeSignIn: {
  signIn: () => new Promise((ok, no) => { window.tries++; window.answer = {ok, no}; })}}};
"""


@pytest.fixture
def login(site, browser):
    contexts = []

    def open_login(script=""):
        ctx = browser.new_context(viewport={"width": 412, "height": 860})
        contexts.append(ctx)
        ctx.add_init_script(script)
        page = ctx.new_page()
        page.set_default_timeout(8000)
        page.route("**/*", lambda x: x.continue_() if x.request.url.startswith(site) else x.abort())
        page.goto(site + "/auth/login")
        return page

    yield open_login
    for ctx in contexts:
        ctx.close()


def says(page, message):
    page.wait_for_function("m => document.getElementById('err').textContent === m", arg=message)
    assert page.inner_text("#go") == "Sign in with Google" and page.is_enabled("#go")


def tap(page):
    page.click("#go")
    assert page.inner_text("#go") == "Signing in..." and page.is_disabled("#go")
    assert page.inner_text("#err") == ""


@pytest.mark.parametrize("error,shown", [("cancelled", UNFINISHED), ("Google sign-in failed: 10", "Google sign-in failed: 10")])
def test_app_says_why_and_lets_him_try_again(login, error, shown):
    page = login(FAKE_APP)
    for n in (1, 2):
        tap(page)
        page.evaluate("m => answer.no(new Error(m))", error)
        says(page, shown)
        assert page.evaluate("tries") == n


@pytest.mark.parametrize("call,shown", [
    ("google_.error_callback({type: 'popup_closed'})", UNFINISHED),
    ("google_.error_callback({type: 'popup_failed_to_open'})", BLOCKED),
    ("google_.callback({error: 'access_denied'})", UNFINISHED),
])
def test_browser_window_closed_blocked_or_refused(login, call, shown):
    page = login(FAKE_GOOGLE)
    tap(page)
    page.evaluate(call)
    says(page, shown)
    tap(page)  # the old message is gone and a second try reaches Google
    assert page.evaluate("tries") == 2


def test_google_script_that_never_loaded(login):
    page = login()
    page.click("#go")
    says(page, "Google sign-in didn't load. Check your connection and try again.")


def test_failed_exchange_and_unreachable_server(login):
    page = login(FAKE_GOOGLE)
    page.route("**/auth/exchange", lambda x: x.fulfill(status=403, json={"detail": "Not on the list."}))
    tap(page)
    page.evaluate("google_.callback({code: 'made-up'})")
    says(page, "Not on the list.")
    page.route("**/auth/exchange", lambda x: x.abort())
    tap(page)
    page.evaluate("google_.callback({code: 'made-up'})")
    says(page, "Couldn't reach SheepShed. Check your connection and try again.")


def test_good_sign_in_lands_on_the_shelf_with_no_message(login, site):
    page = login(FAKE_GOOGLE)
    page.route("**/auth/exchange", lambda x: x.fulfill(json={"email": "tester@shepherdsecurity.mn"}))
    page.route(site + "/", lambda x: x.fulfill(body="<p id=shelf>shelf</p>", content_type="text/html"))
    tap(page)
    page.evaluate("google_.callback({code: 'made-up'})")
    page.wait_for_selector("#shelf")
