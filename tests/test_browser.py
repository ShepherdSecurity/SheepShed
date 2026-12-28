"""The real screen in a real browser, at both Fold widths. Skipped where Playwright or its browser isn't installed."""
import io
import socket
import threading
import time

import pytest

pw = pytest.importorskip("playwright.sync_api")

import uvicorn  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from app.ai import AiSettings  # noqa: E402
from app.auth import AuthSettings  # noqa: E402
from app.main import create_app  # noqa: E402
from logic import auth_rules as r  # noqa: E402
from tests.test_scan import UPC, FakeAi, found, item, page as web_page, png, reply, web  # noqa: E402
from tests.test_shelf import picture  # noqa: E402

TESTER = "tester@shepherdsecurity.mn"


@pytest.fixture
def ai():
    return FakeAi()


@pytest.fixture
def site(tmp_path, ai):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = create_app(AuthSettings(client_id="cid", allowed_emails=frozenset([TESTER]), session_secret="s3"), tmp_path / "data", AiSettings(key="k", post=ai),
                     web({"https://maker.example/p": web_page("/p.png"), "https://maker.example/p.png": ("image/png", png("green"))}))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(10)


def bars(code):
    """The black and white stripes of a 13-digit barcode."""
    left = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"]
    right = ["".join("10"[int(b)] for b in x) for x in left]
    mix = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"][int(code[0])]
    out = "101" + "".join(left[int(d)] if m == "L" else right[int(d)][::-1] for d, m in zip(code[1:7], mix))
    return out + "01010" + "".join(right[int(d)] for d in code[7:]) + "101"


@pytest.fixture
def camera(tmp_path):
    """A pretend camera pointed at a box with a barcode on it."""
    im = Image.new("RGB", (640, 480), "white")
    d = ImageDraw.Draw(im)
    for i, b in enumerate(bars("0" + UPC)):
        if b == "1":
            d.rectangle((130 + i * 4, 160, 133 + i * 4, 320), fill="black")
    frame = io.BytesIO()
    im.save(frame, "JPEG", quality=95)
    (tmp_path / "camera.mjpeg").write_bytes(frame.getvalue() * 30)
    return tmp_path / "camera.mjpeg"


@pytest.fixture
def browser(camera):
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch(args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-video-capture={camera}"])
        except pw.Error:
            pytest.skip("no browser installed")
        yield b
        b.close()


def fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth && [...document.querySelectorAll('dialog[open]')].every(d => d.scrollWidth <= d.clientWidth)")


def open_page(site, browser, width):
    ctx = browser.new_context(viewport={"width": width, "height": 860}, has_touch=True, permissions=["clipboard-read", "clipboard-write", "camera"])
    ctx.add_cookies([{"name": r.SESSION_COOKIE, "value": r.sign_session(TESTER, "s3"), "url": site}])
    page = ctx.new_page()
    page.set_default_timeout(8000)
    problems = []
    page.on("pageerror", lambda e: problems.append(str(e)))
    page.route("**/*", lambda x: x.continue_() if x.request.url.startswith((site, "blob:")) else x.abort())
    page.goto(site)
    return page, problems


@pytest.mark.parametrize("width", [344, 412, 820])
def test_add_mark_order_and_got_it(site, browser, tmp_path, width):
    page, problems = open_page(site, browser, width)

    red, blue = tmp_path / "red.jpg", tmp_path / "blue.jpg"
    red.write_bytes(picture(2400, 1800, "red"))
    blue.write_bytes(picture(600, 800, "blue"))
    page.click("#add-first")
    page.click("text=Type it in")
    page.click("#sheet .foot .primary")
    assert page.inner_text("#sheet .err") == "Give it a name."
    page.set_input_files("#sheet input[capture]", red)
    page.set_input_files("#sheet input[multiple]", [blue])
    page.wait_for_selector(".shot:nth-child(2)")
    page.fill("#sheet [data-field=name]", "Cat6 <b>plenum</b> blue")
    page.click("#sheet .picks >> text=Cable")
    assert fits(page)
    page.click("text=Save, add another")
    page.wait_for_selector("text=saved")
    page.fill("#sheet [data-field=name]", "J-hook 2 inch")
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


def test_scan_a_new_box_then_scan_it_again(site, browser, ai):
    page, problems = open_page(site, browser, 384)
    ai.replies = [reply({"products": [item(unsure=["detail"])]}), reply(found(pages=["https://maker.example/p"]), links=["https://maker.example/p"])]
    page.click("#add-first")
    page.click("text=Scan a barcode")
    page.wait_for_selector("text=Check it", timeout=15000)
    assert page.input_value("[data-field=name]") == "Cat6 plenum blue" and page.input_value("[data-field=part_number]") == "C6-P"
    assert page.locator(".picks [aria-pressed=true]", has_text="Cable").count() == 1
    assert page.locator(".check").count() == 1 and page.locator("text=Barcode 0036000291452").count() == 1
    assert page.locator(".shot").count() == 1  # what the camera saw
    page.click(".offer")  # the picture from online becomes the cover
    assert page.locator(".shot").count() == 2 and page.locator(".offer").count() == 0
    assert fits(page)
    page.click("#sheet .foot .primary")
    page.wait_for_selector("#sheet", state="hidden")
    rgb = page.locator("#sections .pic img").evaluate("async i => { await i.decode(); const c = document.createElement('canvas').getContext('2d'); c.drawImage(i, 0, 0); return [...c.getImageData(9, 9, 1, 1).data]; }")
    assert rgb[1] > 100 and rgb[0] < 60

    page.click("#add")
    page.click("text=Scan a barcode")
    page.wait_for_selector(".quick", timeout=15000)
    assert len(ai.asked) == 2  # known now: no AI
    with page.expect_response("**/api/products/*"):
        page.click(".quick [data-level=order]")
    assert page.locator(".quick [aria-pressed=true]").inner_text() == "Order"
    page.click("text=Scan another")
    page.wait_for_selector(".quick", timeout=15000)
    page.go_back()
    page.wait_for_selector("#sheet", state="hidden")
    assert page.inner_text("#order-count") == "1" and page.locator("#sections .row").count() == 1
    assert problems == []


def snap(page, tmp_path, n=1, button="#add"):
    page.click(button)
    files = []
    for i in range(n):
        files.append(tmp_path / f"{i}.jpg")
        files[-1].write_bytes(picture(300, 200, ["red", "blue"][i]))
    page.set_input_files("#sheet input[multiple]", files)
    page.click("text=Fill it in for me")


def test_snap_a_shelf_review_skip_and_match(site, browser, ai, tmp_path):
    page, problems = open_page(site, browser, 384)
    ai.replies = [reply({"products": [item(part_number="")]})]
    snap(page, tmp_path, button="#add-first")
    page.click("#sheet .foot .primary")
    page.wait_for_selector("#sheet", state="hidden")

    ai.replies = [reply({"products": [item(same_as=1), item(name="RJ45 ends", section="Connectors & Jacks", part_number="", photos=[1]), item(name="A hand", section="", part_number="")]})]
    snap(page, tmp_path, 2)
    page.wait_for_selector("text=Check these 3")
    page.click("#sheet .foot .primary")
    assert page.inner_text("#sheet .err") == "Is it the same as Cat6 plenum blue?"
    page.click("text=Yes, same thing")
    page.click("#sheet .foot .primary")
    assert page.inner_text("#sheet .err") == "Pick a section."
    page.locator("text=Skip this one").last.click()
    assert fits(page)
    page.click("#sheet .foot .primary")
    page.wait_for_selector("#sheet", state="hidden")
    assert sorted(page.locator("#sections .words b").all_inner_texts()) == ["Cat6 plenum blue", "RJ45 ends"]
    assert problems == []


def test_when_the_ai_cant_help_the_photo_is_kept_and_typing_works(site, browser, ai, tmp_path):
    page, problems = open_page(site, browser, 384)
    ai.replies = [reply("nonsense")]
    snap(page, tmp_path, button="#add-first")
    page.wait_for_selector("text=Try a closer photo")
    assert page.locator(".shot").count() == 1
    page.fill("[data-field=name]", "Mystery clip")
    page.click(".picks >> text=Other")
    page.click("#sheet .foot .primary")
    page.wait_for_selector("#sheet", state="hidden")
    assert page.locator("#sections .pic img").count() == 1
    page.click("#menu-button")
    page.wait_for_selector("text=AI this month: $0.00 of $10")
    assert problems == []


@pytest.mark.parametrize("width", [344, 820])
def test_scan_a_receipt_check_it_and_see_the_last_purchase(site, browser, ai, tmp_path, width):
    page, problems = open_page(site, browser, width)
    page.click("#add-first")
    assert page.locator("text=Scan a receipt").count() == 0  # nothing to match yet
    page.click("text=Type it in")
    page.fill("#sheet [data-field=name]", "Cat6 plenum blue")
    page.click("#sheet .picks >> text=Cable")
    page.click("#sheet .picks >> text=Order")
    page.click("#sheet .foot .primary")
    page.wait_for_selector("#sheet", state="hidden")

    shot = tmp_path / "order.jpg"
    shot.write_bytes(picture(1080, 5000, "white"))  # a long screenshot is cut up, not squeezed
    base = {"name": "", "part_number": "", "quantity": "2", "line_total": "", "url": "", "stock": True, "same_as": None, "unsure": []}
    ai.replies = [reply({"vendor": "ADI", "date": "2026-12-12", "order_number": "SO-1", "lines": [
        {**base, "text": "CAT6 PLEN BLU 1000FT", "name": "Cat6 plenum blue", "unit_price": "189.00", "url": "https://adi.example/c6"},
        {**base, "text": "AVeryLongPartDescriptionWithNoSpacesAtAll-1234567890-ABCDEFGHIJ", "unit_price": "4.00", "stock": False}]})] * 2

    def scan():
        page.click("#add")
        page.click("text=Scan a receipt")
        page.set_input_files("#sheet input[multiple]", shot)
        page.wait_for_selector(".line")

    scan()
    pieces = [b for b in ai.asked[0]["messages"][0]["content"] if b["type"] == "image"]
    assert len(pieces) > 1
    ticks = page.locator(".line input[type=checkbox]")
    assert [ticks.nth(0).is_checked(), ticks.nth(1).is_checked()] == [True, False]
    assert fits(page)
    page.click("#sheet .foot .primary")
    page.wait_for_selector("#sheet", state="hidden")
    assert page.inner_text("#toast span") == "Cat6 plenum blue is Full"

    page.click(".words")
    assert "Last: ADI · Dec 12 · $189.00" in page.inner_text("#sheet .history").replace(", 2026", "")
    assert page.get_attribute("#sheet .reorder", "href") == "https://adi.example/c6"
    assert fits(page)
    page.click("#sheet .close")
    page.wait_for_selector("#sheet", state="hidden")

    scan()
    assert "already saved" in page.inner_text("#sheet .notice")
    page.click("#sheet .foot .primary")
    page.wait_for_selector("text=Save anyway")
    assert "already saved" in page.inner_text("#sheet .err")
    page.click("text=Save anyway")
    page.wait_for_selector("#sheet", state="hidden")
    page.click(".words")
    page.click("text=Before that (1)")
    assert not problems
