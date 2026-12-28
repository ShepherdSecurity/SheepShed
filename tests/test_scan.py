import base64
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import webpics
from app.ai import Ai, AiSettings, cost
from app.auth import AuthSettings
from app.main import create_app
from logic import auth_rules as r
from logic.barcodes import is_retail, tidy
from tests.test_shelf import add, picture, shelf

TESTER = "tester@shepherdsecurity.mn"
UPC = "036000291452"
JPEG = base64.b64encode(picture(40, 30)).decode()


def item(**kw):
    return {"name": "Cat6 plenum blue", "brand": "Acme", "part_number": "C6-P", "detail": "1000 ft box", "section": "cable", "barcode": "", "photos": [0], "same_as": None, "unsure": [], **kw}


def found(**kw):
    return {"found": True, "name": "", "brand": "", "part_number": "", "detail": "", "section": "", "pages": [], **kw}


def reply(answer, usage=None, links=(), stop="end_turn", status=200):
    blocks = [{"type": "text", "text": "Let me look."}] if links else []
    if links:
        blocks.append({"type": "web_search_tool_result", "tool_use_id": "x", "content": [{"type": "web_search_result", "url": u, "title": "t"} for u in links]})
    blocks.append({"type": "text", "text": answer if isinstance(answer, str) else json.dumps(answer)})
    return httpx.Response(status, json={"content": blocks, "stop_reason": stop, "usage": usage or {"input_tokens": 2000, "output_tokens": 300}})


class FakeAi:
    def __init__(self):
        self.replies, self.asked = [], []

    def __call__(self, payload, key):
        self.asked.append(payload)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def text(self, n=-1):
        return self.asked[n]["messages"][0]["content"][-1]["text"]


@pytest.fixture
def fake():
    return FakeAi()


@pytest.fixture
def make(tmp_path, fake):
    def go(key="k", budget=10.0, get_page=None):
        app = create_app(AuthSettings(allowed_emails=frozenset([TESTER]), session_secret="s3"), tmp_path / "data", AiSettings(key=key, budget=budget, post=fake), get_page)
        c = TestClient(app, base_url="https://testserver", headers={"x-ss": "1"})
        c.cookies.set(r.SESSION_COOKIE, r.sign_session(TESTER, "s3"))
        return c
    return go


@pytest.fixture
def c(make):
    return make()


def read(c, photos=1, **kw):
    return c.post("/api/ai/read", json={"photos": [JPEG] * photos, **kw})


# --- barcodes ---

def test_one_spelling_per_barcode():
    assert tidy(UPC) == tidy("0" + UPC) == tidy("00" + UPC) == tidy("0 36000-29145 2") == "0036000291452"
    assert tidy("AB-12 3") == "AB-12 3" and tidy("12345678") == "12345678"
    assert is_retail(UPC) and is_retail("4006381333931") and is_retail("96385074")
    assert not is_retail("036000291453") and not is_retail("12345") and not is_retail("")


def test_a_saved_barcode_finds_its_product_and_belongs_to_one(c):
    p = add(c, barcode=UPC)
    assert p["barcodes"] == [tidy(UPC)] and shelf(c)["products"][0]["barcodes"] == [tidy(UPC)]
    other = add(c, "J-hook")
    clash = c.post(f"/api/products/{other['id']}/barcodes", json={"code": "0" + UPC})
    assert clash.status_code == 409 and "Cat6 blue" in clash.json()["detail"]
    assert c.post("/api/products", json={"name": "Third", "section_id": 1, "barcode": UPC}).status_code == 409
    assert len(shelf(c)["products"]) == 2  # the clash left nothing half-made
    for _ in range(2):
        assert c.post(f"/api/products/{p['id']}/barcodes", json={"code": "LOT-99"}).json()["barcodes"] == [tidy(UPC), "LOT-99"]
    assert c.post(f"/api/products/{p['id']}/barcodes/remove", json={"code": UPC}).json()["barcodes"] == ["LOT-99"]
    assert c.post(f"/api/products/{p['id']}/barcodes", json={"code": "x"}).status_code == 422


# --- reading photos ---

def test_a_photo_comes_back_filled_in(c, fake):
    fake.replies = [reply({"products": [item(barcode=UPC, unsure=["detail", "nonsense"])]})]
    got = read(c).json()["items"]
    cable = shelf(c)["sections"][0]["id"]
    assert got == [{"name": "Cat6 plenum blue", "brand": "Acme", "part_number": "C6-P", "detail": "1000 ft box", "section_id": cable, "photos": [0], "same_as": None,
                    "unsure": ["detail"], "barcode": tidy(UPC)}]
    content = fake.asked[0]["messages"][0]["content"]
    assert [b["type"] for b in content] == ["text", "image", "text"] and content[1]["source"]["media_type"] == "image/jpeg"
    assert '"J-hooks & Support"' in fake.text()
    assert shelf(c)["products"] == []  # reading never saves


def test_several_products_in_one_photo(c, fake):
    fake.replies = [reply({"products": [item(), item(name="RJ45 ends", photos=[1, 1, 7, "0"]), item(name="", brand="", part_number="")]})]
    got = read(c, photos=2).json()["items"]
    assert [(x["name"], x["photos"]) for x in got] == [("Cat6 plenum blue", [0]), ("RJ45 ends", [1])]


def test_match_to_a_product_we_have_and_made_up_ones_are_dropped(c, fake):
    p = add(c, "RJ45 ends", detail="Bag of 100")
    fake.replies = [reply({"products": [item(same_as=p["id"]), item(same_as=999, section="Made up", barcode="036000291453")]})]
    a, b = read(c).json()["items"]
    assert f"{p['id']} | RJ45 ends | Bag of 100" in fake.text()
    assert a["same_as"] == p["id"]
    assert (b["same_as"], b["section_id"], b["barcode"]) == (None, 0, "")


def test_scanned_barcode_goes_on_the_one_product(c, fake):
    fake.replies = [reply({"products": [item(barcode="4006381333931"), item(name="Something behind it")]})]
    got = read(c, barcode=UPC).json()["items"]
    assert len(got) == 1 and got[0]["barcode"] == tidy(UPC) and len(fake.asked) == 1


def test_barcode_the_photo_cant_explain_is_looked_up_and_marked(c, fake):
    fake.replies = [reply({"products": []}), reply(found(name="J-hook 2 inch", section="J-hooks & Support"), links=["https://a.example/x"])]
    got = read(c, barcode=UPC).json()["items"][0]
    assert got["name"] == "J-hook 2 inch" and got["barcode"] == tidy(UPC) and set(got["unsure"]) == {"name", "section"}
    assert tidy(UPC) in fake.text() and fake.asked[1]["tools"][0]["name"] == "web_search"
    fake.replies = [reply({"products": []}), reply({**found(), "found": False}, links=["https://a.example/x"])]
    got = read(c, barcode=UPC).json()["items"][0]
    assert got["name"] == "" and got["barcode"] == tidy(UPC)  # nothing made up


@pytest.mark.parametrize("bad", ["not json", "[]", {"products": "none"}, {"products": [5, None]}, {}])
def test_bad_answers_never_break_it(c, fake, bad):
    fake.replies = [reply(bad)]
    res = read(c)
    assert (res.status_code, res.json().get("items")) in ((502, None), (200, []))


def test_cut_off_or_refused_answers_are_not_used(c, fake):
    for stop in ("max_tokens", "refusal"):
        fake.replies = [reply({"products": [item()]}, stop=stop)]
        assert read(c).status_code == 502


def test_bad_photos_are_refused_before_any_money_is_spent(c, fake):
    for photos in ([base64.b64encode(b"hello").decode()], ["%%%"], [], [JPEG] * 7):
        assert c.post("/api/ai/read", json={"photos": photos}).status_code == 422
    assert fake.asked == []


# --- money ---

def test_every_call_is_logged_even_when_the_answer_is_useless(c, fake):
    fake.replies = [reply("not json", usage={"input_tokens": 1_000, "output_tokens": 2_000})]
    read(c)
    s = c.get("/api/ai/status").json()
    assert s == {"ready": True, "spent": 0.0011, "budget": 10.0}


def test_cost():
    assert cost("claude-haiku-5-5", {"input_tokens": 20_000, "output_tokens": 1_000, "server_tool_use": {"web_search_requests": 2}}) == pytest.approx(0.0225)
    assert cost("claude-haiku-5-5", {"input_tokens": 200_000}) == pytest.approx(0.1)
    assert cost("something-new", {"input_tokens": 1_000_000}) >= 10


def test_over_budget_stops_the_ai_and_nothing_else(make, fake):
    c = make(budget=0.0005)
    fake.replies = [reply({"products": []}, usage={"input_tokens": 1_000, "output_tokens": 1_000})]
    assert read(c).status_code == 200
    res = read(c)
    assert res.status_code == 402 and "budget" in res.json()["detail"] and len(fake.asked) == 1
    assert add(c)["name"] == "Cat6 blue"
    with c.app.state.db.connect() as con:
        con.execute("UPDATE ai_usage SET created_at = '2020-01-31T23:59:59+00:00'")  # last month's spend doesn't count
    fake.replies = [reply({"products": []})]
    assert read(c).status_code == 200


def test_no_key_says_so(make, fake):
    c = make(key="")
    res = read(c)
    assert res.status_code == 503 and "ANTHROPIC_API_KEY" in res.json()["detail"] and fake.asked == []
    assert c.get("/api/ai/status").json()["ready"] is False


@pytest.mark.parametrize("problem", [httpx.ConnectTimeout("slow"), httpx.Response(401, json={"error": {"type": "authentication_error"}}), httpx.Response(529, json={}), httpx.Response(502, text="<html>")])
def test_api_trouble_is_said_plainly(c, fake, problem):
    fake.replies = [problem]
    res = read(c)
    assert res.status_code == 502 and "AI" in res.json()["detail"]
    assert c.get("/api/ai/status").json()["spent"] == 0


# --- pictures from online ---

def png(color, w=400):
    out = io.BytesIO()
    Image.new("RGB", (w, w), color).save(out, "PNG")
    return out.getvalue()


def public(host, *a, **k):
    return [(0, 0, 0, "", ("93.184.216.34", 443))]


def web(pages):
    """A pretend internet: {url: (type, body)} or {url: redirect}. Checks each request goes to the address that was vetted."""
    def handler(req):
        assert req.url.host == "93.184.216.34" and req.extensions["sni_hostname"] == req.headers["host"]
        got = pages.get(f"https://{req.headers['host']}{req.url.raw_path.decode()}")
        if got is None:
            return httpx.Response(404)
        if isinstance(got, str):
            return httpx.Response(302, headers={"location": got})
        return httpx.Response(200, headers={"content-type": got[0]}, content=got[1])
    return lambda url, limit, kinds: webpics.fetch(url, limit, kinds, transport=httpx.MockTransport(handler), resolve=public)


def page(img):
    return "text/html; charset=utf-8", f'<html><meta property="og:image" content="{img}"></html>'.encode()


def test_pictures_come_from_pages_the_search_really_returned(make, fake):
    data = json.dumps({"@graph": [{"@type": ["Product"], "image": [{"url": "/product.png"}]}]})
    c = make(get_page=web({
        "https://a.example/p": ("text/html", f'<meta property="og:image" content="/logo.png"><script type="application/ld+json">{data}</script>'.encode()),
        "https://a.example/product.png": ("image/png", png("red")), "https://a.example/logo.png": ("image/png", png("black")),
        "https://b.example/p": "https://www.b.example/p", "https://www.b.example/p": page("https://cdn.example/b.png"), "https://cdn.example/b.png": ("image/png", png("blue")),
        "https://c.example/p": page("/tiny.png"), "https://c.example/tiny.png": ("image/png", png("green", 50)),
        "https://made-up.example/p": page("/x.png"), "https://made-up.example/x.png": ("image/png", png("pink")),
    }))
    real = [f"https://{x}.example/p" for x in "abcd"]
    fake.replies = [reply(found(pages=[*real, "https://made-up.example/p"]), links=real, usage={"input_tokens": 1, "output_tokens": 1, "server_tool_use": {"web_search_requests": 1}})]
    got = c.post("/api/ai/pictures", json={"brand": "Acme", "part_number": "C6-P"}).json()["pictures"]
    assert [p["site"] for p in got] == ["a.example", "b.example"]
    im = Image.open(io.BytesIO(base64.b64decode(got[0]["jpeg"])))
    assert im.size == (400, 400) and im.getpixel((9, 9))[0] > 200  # the product data's picture, not the logo
    assert c.get("/api/ai/status").json()["spent"] == 0.01


def test_no_picture_found_is_just_an_empty_list(make, fake):
    c = make(get_page=web({}))
    fake.replies = [reply({**found(pages=["https://a.example/p"]), "found": False}, links=["https://a.example/p"]), reply(found(pages=["https://a.example/p"]), links=["https://a.example/p"])]
    for _ in range(2):
        assert c.post("/api/ai/pictures", json={"name": "J-hook"}).json() == {"pictures": []}
    assert c.post("/api/ai/pictures", json={}).status_code == 422


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.5", "192.168.1.1", "172.17.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fd00::1", "fe80::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1"])
def test_private_addresses_are_refused(address):
    def resolve(*a, **k):
        return [(0, 0, 0, "", ("93.184.216.34", 443)), (0, 0, 0, "", (address, 443))]
    with pytest.raises(webpics.Refused):
        webpics.public_address("sneaky.example", resolve)


def test_only_plain_https_small_and_the_right_kind():
    big = web({"https://a.example/big": ("image/png", b"x" * 100), "https://a.example/away": "http://a.example/big", "https://a.example/loop": "https://a.example/loop"})
    for url in ("http://a.example/big", "https://a.example:8443/big", "https://u:p@a.example/big", "ftp://a.example/", "https://a.example/away", "https://a.example/loop", "https://a.example/none"):
        with pytest.raises(webpics.Refused):
            big(url, 1000, ("image/",))
    with pytest.raises(webpics.Refused):
        big("https://a.example/big", 50, ("image/",))
    with pytest.raises(webpics.Refused):
        big("https://a.example/big", 1000, ("text/html",))
    assert big("https://a.example/big", 1000, ("image/",)) == ("https://a.example/big", b"x" * 100)


def test_a_paused_search_is_continued(tmp_path, fake):
    from app.db import Database
    db = Database(tmp_path)
    db.prepare()
    fake.replies = [reply("still looking", links=["https://a.example/p"], stop="pause_turn"), reply(found(pages=["https://a.example/p"]))]
    _, pages = Ai(AiSettings(key="k", post=fake), db).look_up({"name": "J-hook"}, [{"id": 1, "name": "Cable"}])
    assert pages == ["https://a.example/p"] and fake.asked[1]["messages"][1]["role"] == "assistant"
