import io

import pytest
from PIL import Image

X = {"x-ss": "1"}


def picture(w=3000, h=2000, color="red", fmt="JPEG", **kw):
    out = io.BytesIO()
    Image.new("RGBA" if fmt == "PNG" else "RGB", (w, h), color).save(out, fmt, **kw)
    return out.getvalue()


@pytest.fixture
def c(signed_in):
    signed_in.headers.update(X)
    return signed_in


def shelf(c):
    return c.get("/api/shelf").json()


def add(c, name="Cat6 blue", section="Cable", **more):
    sid = next(s["id"] for s in shelf(c)["sections"] if s["name"] == section)
    res = c.post("/api/products", json={"name": name, "section_id": sid, **more})
    assert res.status_code == 201, res.text
    return res.json()


def snap(c, p, data=None):
    return c.post(f"/api/products/{p['id']}/photos", content=data or picture())


def files(c):
    return sorted(c.app.state.db.data_dir.joinpath("photos").glob("*"))


def test_everything_needs_sign_in_and_changes_need_our_page(client, signed_in):
    assert signed_in.post("/api/products", json={"name": "x", "section_id": 1}).status_code == 400
    client.cookies.clear()
    for path in ("/api/shelf", "/photos/1/thumb", "/app.js"):
        assert client.get(path).status_code == 401
    assert client.post("/api/products", json={}, headers=X).status_code == 401


def test_new_product_starts_full_on_the_truck(c):
    p = add(c, "  RJ45 ends ", "Connectors & Jacks")
    places = {x["id"]: x["name"] for x in shelf(c)["locations"]}
    assert (p["name"], p["level"], places[p["location_id"]], p["photos"]) == ("RJ45 ends", "full", "Truck", [])


@pytest.mark.parametrize("level", ["half", "order", "full"])
def test_each_button_saves(c, level):
    p = add(c, detail="1000 ft")
    assert c.patch(f"/api/products/{p['id']}", json={"level": level}).status_code == 200
    again = shelf(c)["products"]
    assert [(x["level"], x["name"], x["detail"]) for x in again] == [(level, "Cat6 blue", "1000 ft")]


def test_order_is_on_the_list_once_and_got_it_clears_it(c):
    p = add(c)
    for _ in range(2):
        c.patch(f"/api/products/{p['id']}", json={"level": "order"})
    assert c.patch(f"/api/products/{p['id']}", json={"order_quantity": "2"}).json()["order_quantity"] == "2"
    assert [x["id"] for x in shelf(c)["products"] if x["level"] == "order"] == [p["id"]]
    done = c.patch(f"/api/products/{p['id']}", json={"level": "full"}).json()
    assert (done["level"], done["order_quantity"]) == ("full", "")


def test_bad_values_are_refused_and_change_nothing(c):
    p = add(c)
    url = f"/api/products/{p['id']}"
    for bad in ({"level": "low"}, {"name": "  "}, {"section_id": 999}, {"location_id": 999}, {"id": 5}, {"name": "x" * 121}):
        assert c.patch(url, json=bad).status_code == 422, bad
    assert c.post("/api/products", json={"name": "x", "section_id": 999}).status_code == 422
    assert c.patch("/api/products/999", json={"level": "half"}).status_code == 404
    assert shelf(c)["products"] == [p]


def test_vendor_and_last_purchase_show(c):
    p = add(c, vendor="")
    with c.app.state.db.connect() as con:
        for day, cents in (("2026-12-12", 18900), ("2026-11-01", 17500)):
            con.execute("INSERT INTO purchases (product_id, vendor, bought_on, unit_price_cents, created_at) VALUES (?, 'Supply house', ?, ?, 'now')", (p["id"], day, cents))
    got = shelf(c)["products"][0]
    assert (got["buy_from"], got["last_bought_on"], got["last_price_cents"]) == ("Supply house", "2026-12-12", 18900)
    assert c.patch(f"/api/products/{p['id']}", json={"vendor": "Online"}).json()["buy_from"] == "Online"


def test_photo_is_resized_with_a_thumbnail(c):
    p = snap(c, add(c)).json()
    assert len(p["photos"]) == 1
    full, thumb = (c.get(f"/photos/{p['photos'][0]}/{s}") for s in ("full", "thumb"))
    assert Image.open(io.BytesIO(full.content)).size == (1600, 1067)
    assert Image.open(io.BytesIO(thumb.content)).size == (360, 360)
    assert full.headers["content-type"] == "image/jpeg" and "private" in full.headers["cache-control"]


def test_photo_is_turned_upright_and_loses_its_location(c):
    exif = Image.Exif()
    exif[0x0112] = 6  # taken sideways
    exif.get_ifd(0x8825)[1] = "N"
    p = snap(c, add(c), picture(400, 200, exif=exif)).json()
    im = Image.open(io.BytesIO(c.get(f"/photos/{p['photos'][0]}/full").content))
    assert im.size == (200, 400) and not dict(im.getexif())


def test_see_through_png_gets_a_white_background(c):
    p = snap(c, add(c), picture(50, 50, (0, 0, 0, 0), "PNG")).json()
    im = Image.open(io.BytesIO(c.get(f"/photos/{p['photos'][0]}/full").content))
    assert min(im.getpixel((25, 25))) > 250


def test_not_a_picture_is_refused_and_nothing_is_kept(c):
    p = add(c)
    for bad in (b"hello", picture()[:500], b"<svg xmlns='http://www.w3.org/2000/svg'/>"):
        res = snap(c, p, bad)
        assert res.status_code == 422 and "picture" in res.json()["detail"]
    assert snap(c, {"id": 999}).status_code == 404
    assert files(c) == [] and shelf(c)["products"][0]["photos"] == []


def test_several_photos_cover_and_remove(c):
    p = add(c)
    for color in ("red", "green", "blue"):
        p = snap(c, p, picture(60, 60, color)).json()
    a, b, d = p["photos"]
    assert c.post(f"/api/photos/{d}/cover").json()["photos"] == [d, a, b]
    assert c.delete(f"/api/photos/{a}").json()["photos"] == [d, b]
    assert c.get(f"/photos/{a}/thumb").status_code == 404 and len(files(c)) == 4
    c.delete(f"/api/products/{p['id']}")
    assert files(c) == [] and shelf(c)["products"] == []


def test_sections_add_rename_and_reorder(c):
    p = add(c)
    added = c.post("/api/sections", json={"name": "Batteries"}).json()
    assert added[-1]["name"] == "Batteries"
    cable = added[0]["id"]
    assert c.patch(f"/api/sections/{cable}", json={"name": "Wire"}).json()[0]["name"] == "Wire"
    ids = [s["id"] for s in added][::-1]
    assert [s["id"] for s in c.put("/api/sections/order", json={"ids": ids}).json()] == ids
    s = shelf(c)
    assert s["sections"][0]["name"] == "Batteries" and s["products"][0]["section_id"] == p["section_id"]
    assert c.post("/api/sections", json={"name": "batteries"}).status_code == 409
    assert c.post("/api/sections", json={"name": " "}).status_code == 422
    assert c.put("/api/sections/order", json={"ids": ids[:-1]}).status_code == 409
    assert c.patch("/api/sections/999", json={"name": "Nope"}).status_code == 404
