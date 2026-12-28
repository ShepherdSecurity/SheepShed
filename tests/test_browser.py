"""The real screen in a real browser, at both Fold widths. Skipped where Playwright or its browser isn't installed."""
import socket
import threading
import time

import pytest

pw = pytest.importorskip("playwright.sync_api")

import uvicorn  # noqa: E402

from app.auth import AuthSettings  # noqa: E402
from app.main import create_app  # noqa: E402
from logic import auth_rules as r  # noqa: E402
from tests.test_shelf import picture  # noqa: E402

TESTER = "tester@shepherdsecurity.mn"


@pytest.fixture
def site(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(AuthSettings(client_id="cid", allowed_emails=frozenset([TESTER]), session_secret="s3"), tmp_path / "data")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(10)


@pytest.fixture
def browser():
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except pw.Error:
            pytest.skip("no browser installed")
        yield b
        b.close()


def fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('dialog[open]')].every(d => d.scrollWidth <= d.clientWidth)")


@pytest.mark.parametrize("width", [344, 412, 820])
def test_add_mark_order_and_got_it(site, browser, tmp_path, width):
    ctx = browser.new_context(viewport={"width": width, "height": 860}, has_touch=True, permissions=["clipboard-read", "clipboard-write"])
    ctx.add_cookies([{"name": r.SESSION_COOKIE, "value": r.sign_session(TESTER, "s3"), "url": site}])
    page = ctx.new_page()
    page.set_default_timeout(8000)
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.route("**/*", lambda x: x.continue_() if x.request.url.startswith((site, "blob:")) else x.abort())
    page.goto(site)

    red, blue = tmp_path / "red.jpg", tmp_path / "blue.jpg"
    red.write_bytes(picture(2400, 1800, "red"))
    blue.write_bytes(picture(600, 800, "blue"))
    page.click("#add-first")
    page.click("#sheet .foot .primary")
    assert page.inner_text("#sheet .err") == "Give it a name."
    page.set_input_files("#sheet input[capture]", red)
    page.set_input_files("#sheet input[multiple]", [blue])
    page.wait_for_selector(".shot:nth-child(2)")
    page.fill("#sheet input[maxlength='120']", "Cat6 <b>plenum</b> blue")
    page.click("#sheet .picks >> text=Cable")
    assert fits(page)
    page.click("text=Save, add another")
    page.wait_for_selector("text=saved")
    page.fill("#sheet input[maxlength='120']", "J-hook 2 inch")
    page.click("#sheet .picks >> text=J-hooks")
    page.click("text=More (optional)")
    page.get_by_label("Buy it from").fill("Supply house")
    page.click("#sheet .foot .primary")
    page.wait_for_selector("#sheet", state="hidden")

    assert page.locator("#sections h2").all_inner_texts() == ["Cable", "J-hooks & Support"]
    cable, hook = page.locator("#sections .row", has_text="Cat6 <b>plenum</b> blue"), page.locator("#sections .row", has_text="J-hook 2")
    assert cable.locator(".pic img").evaluate("i => i.decode().then(() => i.naturalWidth)") == 360
    assert hook.locator(".pic svg").count() == 1
    assert fits(page)
    small = page.evaluate("[...document.querySelectorAll('button')].filter(b => b.offsetParent && (b.offsetHeight < 44 || b.offsetWidth < 44)).map(b => b.innerText)")
    assert small == []

    cable.locator("[data-level=half]").click()
    with page.expect_response("**/api/products/*"):
        hook.locator("[data-level=order]").click()
    page.reload()
    assert cable.locator("[aria-pressed=true]").inner_text() == "Half"
    assert hook.locator("[aria-pressed=true]").inner_text() == "Order"
    assert page.inner_text("#order-count") == "1"

    page.click("#chips >> text=Half")
    assert page.locator("#sections .row").count() == 1
    page.click("#chips >> text=All")
    page.fill("#search", "supply hook")
    assert page.locator("#sections .row").count() == 1
    page.fill("#search", "")

    cable.locator(".pic").click()
    assert page.locator("#viewer img").count() == 2
    page.go_back()  # the phone's Back button closes it and stays in the app
    page.wait_for_selector("#viewer", state="hidden")

    page.click("#tab-orders")
    assert page.locator("#orders h2").all_inner_texts() == ["Supply house"]
    page.click("[aria-label='One more']")
    page.click("text=Copy list")
    page.wait_for_selector("text=List copied")
    assert page.evaluate("navigator.clipboard.readText()") == "Supply house\n- 1 x J-hook 2 inch"
    assert fits(page)
    page.click("text=Got it")
    page.wait_for_selector("text=Nothing to order")
    page.click("text=Undo")
    assert page.inner_text("#orders .qty span") == "1"
    with page.expect_response("**/api/products/*"):
        page.click("text=Got it")
    page.reload()
    page.wait_for_selector("#sections .row")
    assert hook.locator("[aria-pressed=true]").inner_text() == "Full" and page.locator("#order-count").is_hidden()

    page.click("#menu-button")
    page.click("text=Edit sections")
    with page.expect_response("**/order"):
        page.click("[aria-label='Move J-hooks & Support up']")
    with page.expect_response("**/order"):
        page.click("[aria-label='Move J-hooks & Support up']")
    page.click("#sheet .close")
    page.wait_for_selector("#sheet", state="hidden")
    assert page.locator("#sections h2").all_inner_texts() == ["J-hooks & Support", "Cable"]
    assert problems == []
