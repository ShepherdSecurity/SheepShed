import base64
from datetime import date

import pytest

from logic.receipts import cents, count, day, match
from tests.test_scan import JPEG, c, fake, make, reply  # noqa: F401  (fixtures)
from tests.test_shelf import add, files, shelf

PDF = base64.b64encode(b"%PDF-1.4 order").decode()


def line(**kw):
    return {"text": "CAT6 PLEN BLU 1000", "name": "Cat6 plenum", "part_number": "", "quantity": "2", "unit_price": "189.00", "line_total": "378.00", "url": "", "stock": True,
            "same_as": None, "unsure": [], **kw}


def receipt(*lines, **kw):
    return reply({"vendor": "ADI", "date": "2026-12-12", "order_number": "SO-1001", "lines": list(lines) or [line()], **kw})


def scan(c, **kw):
    return c.post("/api/ai/receipt", json={"pages": [JPEG], **kw})


def save(c, *lines, **kw):
    body = {"vendor": "ADI", "bought_on": "2026-12-12", "order_number": "SO-1001", "lines": [{"text": "CAT6 PLEN BLU 1000", "quantity": "2", "unit_price_cents": 18900, **x} for x in lines], **kw}
    return c.post("/api/receipts", json=body)


def product(c, i):
    return next(p for p in shelf(c)["products"] if p["id"] == i)


def test_matching_is_remembered_then_part_number_then_name():
    def p(i, name, part="", level="full"):
        return {"id": i, "name": name, "part_number": part, "level": level}
    shed = [p(1, "J-hook 2 inch", "JH-2"), p(2, "Cat6 blue", "C6-P"), p(3, "Cat6 white")]
    x = {"text": "CAT 6, white!", "name": "Cat6 white", "part_number": "c6 p"}
    assert match(x, shed, {"cat 6 white": 1}) == (1, True)
    assert match(x, shed, {"cat 6 white": 99}) == (2, True)  # part number beats the name
    assert match({**x, "part_number": ""}, shed, {}) == (3, True)
    assert match({"name": "something"}, shed, {}, suggested=1) == (1, False)
    assert match({"name": "something", "part_number": "-"}, shed, {}, suggested=99) == (None, True)


def test_two_of_the_same_picks_the_one_to_order_and_asks():
    twins = [{"id": 1, "name": "Ends", "part_number": "RJ45", "level": "full"}, {"id": 2, "name": "Ends", "part_number": "RJ45", "level": "order"}]
    assert match({"part_number": "rj-45"}, twins, {}) == (2, False)


def test_dates_prices_and_counts():
    today = date(2026, 12, 28)
    assert day("2026-12-12", today) == "2026-12-12" and day("2027-05-01", today) == "" and day("12/12/26", today) == "" and day("1999-01-01", today) == ""
    assert (cents("$1,189.00"), cents("0.355"), cents(""), cents("-4"), cents("NaN"), cents("free")) == (118900, 36, None, None, None, None)
    assert (count("2"), count("2.00"), count("0"), count("1.5"), count("")) == (2, 2, None, None, None)


def test_reading_a_receipt_saves_nothing_and_keeps_no_picture(c, fake):
    p = add(c, "Cat6 blue", part_number="C6-P", level="order")
    fake.replies = [receipt(line(part_number="c6p", url="https://adi.example/c6"), line(text="SHIPPING BOX FEE", name="Fee", stock=False, same_as=p["id"], unit_price="", line_total="9", quantity="3", url="javascript:alert(1)"))]
    got = scan(c).json()
    assert (got["vendor"], got["bought_on"], got["order_number"], got["saved_before"]) == ("ADI", "2026-12-12", "SO-1001", "")
    a, b = got["lines"]
    assert (a["product_id"], a["sure"], a["unit_price_cents"], a["quantity"], a["url"]) == (p["id"], True, 18900, "2", "https://adi.example/c6")
    assert (b["product_id"], b["unit_price_cents"], b["unsure"], b["url"]) == (None, 300, ["unit_price"], "")  # not stock, so the AI's pick is ignored
    assert product(c, p["id"])["level"] == "order" and product(c, p["id"])["purchases"] == []
    assert files(c) == [] and fake.asked[0]["messages"][0]["content"][0]["type"] == "image"


def test_saving_fills_it_up_and_shows_the_last_purchase(c):
    p = add(c, level="order", order_quantity="3", vendor="Old place")
    res = save(c, {"product_id": p["id"], "url": "https://adi.example/c6"})
    assert res.status_code == 201, res.text
    got = res.json()["products"][0]
    assert (got["level"], got["order_quantity"], got["buy_from"]) == ("full", "", "ADI")
    assert got["purchases"][0] == {"id": got["purchases"][0]["id"], "vendor": "ADI", "bought_on": "2026-12-12", "quantity": "2", "unit_price_cents": 18900, "url": "https://adi.example/c6"}
    # an older receipt goes underneath and doesn't change where it's ordered from
    got = save(c, {"product_id": p["id"]}, vendor="Menards", bought_on="2026-11-01", order_number="").json()["products"][0]
    assert [x["vendor"] for x in got["purchases"]] == ["ADI", "Menards"] and got["buy_from"] == "ADI"
    # the next one from the same place keeps the link
    got = save(c, {"product_id": p["id"]}, bought_on="2026-12-20", order_number="SO-2").json()["products"][0]
    assert got["purchases"][0]["url"] == "https://adi.example/c6"
    assert c.delete(f"/api/purchases/{got['purchases'][0]['id']}").json()["purchases"][0]["bought_on"] == "2026-12-12"
    assert c.delete("/api/purchases/999").status_code == 404


def test_the_wording_is_remembered_for_that_vendor(c, fake):
    p = add(c, "Blue network cable")
    save(c, {"product_id": p["id"]})
    fake.replies = [receipt(order_number="SO-2"), receipt(order_number="SO-3", vendor="Menards")]
    assert scan(c).json()["lines"][0]["product_id"] == p["id"]
    assert scan(c).json()["lines"][0]["product_id"] is None
    assert '"ADI"' in fake.text()  # it's told the vendor names we use


def test_the_same_order_twice_warns(c, fake):
    p = add(c)
    assert save(c, {"product_id": p["id"]}).status_code == 201
    fake.replies = [receipt()]
    assert scan(c).json()["saved_before"] == "2026-12-12"
    res = save(c, {"product_id": p["id"]}, vendor="adi", order_number="so-1001")
    assert res.status_code == 409 and "already saved" in res.json()["detail"]
    assert len(product(c, p["id"])["purchases"]) == 1
    assert save(c, {"product_id": p["id"]}, again=True).status_code == 201
    # no order number: the same thing at the same price the same day
    assert save(c, {"product_id": p["id"]}, order_number="").status_code == 409
    assert save(c, {"product_id": p["id"], "unit_price_cents": 100}, order_number="").status_code == 201


def test_a_gone_product_saves_nothing(c):
    p = add(c, level="order")
    assert save(c, {"product_id": p["id"]}, {"product_id": 999}).status_code == 404
    assert product(c, p["id"])["purchases"] == [] and product(c, p["id"])["level"] == "order"


@pytest.mark.parametrize("bad", [{"vendor": " "}, {"bought_on": "2999-01-01"}, {"bought_on": "soon"}, {"lines": []}])
def test_a_half_filled_save_is_refused(c, bad):
    p = add(c)
    assert save(c, {"product_id": p["id"]}, **bad).status_code == 422


def test_a_pdf_goes_as_a_document_and_bad_files_cost_nothing(c, fake):
    fake.replies = [receipt()]
    assert scan(c, pages=[], pdf=PDF).status_code == 200
    block = fake.asked[0]["messages"][0]["content"][0]
    assert block["type"] == "document" and block["source"]["media_type"] == "application/pdf"
    for body in ({"pages": []}, {"pdf": base64.b64encode(b"nope").decode(), "pages": []}, {"pages": ["%%%"]}, {"pages": [base64.b64encode(b"x").decode()]}):
        assert c.post("/api/ai/receipt", json=body).status_code == 422
    assert len(fake.asked) == 1 and files(c) == []


def test_nothing_bought_and_over_budget_say_so(c, make, fake):
    fake.replies = [reply({"vendor": "", "date": "", "order_number": "", "lines": []})]
    assert scan(c).status_code == 502
    broke = make(budget=0)
    res = scan(broke)
    assert res.status_code == 402 and "budget" in res.json()["detail"]
