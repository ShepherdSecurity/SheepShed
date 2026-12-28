"""The shelf: products in sections, their photos, Full / Half / Order, and the order list (JSON for static/app.js)."""
import sqlite3
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from typing_extensions import Annotated

from app.db import Database
from app.photos import MAX_BYTES, BadPhoto, PhotoStore
from logic.barcodes import tidy

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Level = Literal["full", "half", "order"]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=4, max_length=100, pattern=r"^[\x21-\x7e]([\x20-\x7e]*[\x21-\x7e])?$"), AfterValidator(tidy)]


class ProductFields(BaseModel):
    model_config = ConfigDict(extra="forbid")
    detail: Text = ""
    brand: Text = ""
    part_number: Text = ""
    vendor: Text = ""
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    level: Level = "full"
    order_quantity: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""


class NewProduct(ProductFields):
    name: Name
    section_id: int
    location_id: Optional[int] = None  # left out = the first location (Truck)
    barcode: Optional[Code] = None


class ProductChange(ProductFields):
    """Only what's sent changes."""
    name: Name = ""
    section_id: int = 0
    location_id: int = 0


class Barcode(BaseModel):
    code: Code


class SectionName(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class SectionOrder(BaseModel):
    ids: list[int] = Field(max_length=200)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def from_our_page(request: Request) -> None:
    """Changes must come from our own page: another site can't send this header."""
    if request.headers.get("x-ss") != "1":
        raise HTTPException(400, "Bad request.")


PRODUCT_SQL = """
SELECT p.id, p.name, p.detail, p.brand, p.part_number, p.vendor, p.notes, p.section_id, p.location_id, p.level, p.order_quantity,
       last.vendor AS last_vendor, last.bought_on AS last_bought_on, last.unit_price_cents AS last_price_cents, last.url AS last_url
FROM products p
LEFT JOIN purchases last ON last.id = (SELECT id FROM purchases WHERE product_id = p.id ORDER BY bought_on DESC, id DESC LIMIT 1)
"""


def read_products(con, product_id=None) -> list:
    where, args = ("WHERE p.id = ?", (product_id,)) if product_id is not None else ("", ())
    products = [dict(x) for x in con.execute(f"{PRODUCT_SQL} {where} ORDER BY p.name COLLATE NOCASE, p.id", args)]
    photos = {}
    for x in con.execute("SELECT id, product_id FROM photos ORDER BY position, id"):
        photos.setdefault(x["product_id"], []).append(x["id"])
    codes = {}
    for x in con.execute("SELECT code, product_id FROM barcodes ORDER BY rowid"):
        codes.setdefault(x["product_id"], []).append(x["code"])
    bought = {}
    for x in con.execute("SELECT id, product_id, vendor, bought_on, quantity, unit_price_cents, url FROM purchases ORDER BY bought_on DESC, id DESC"):
        bought.setdefault(x["product_id"], []).append({k: x[k] for k in x.keys() if k != "product_id"})
    for p in products:
        p["purchases"] = bought.get(p["id"], [])  # newest first
        p["barcodes"] = codes.get(p["id"], [])
        p["photos"] = photos.get(p["id"], [])  # the first one is the cover
        p["buy_from"] = p["vendor"] or p["last_vendor"] or ""
    return products


def one_product(con, product_id: int) -> dict:
    found = read_products(con, product_id)
    if not found:
        raise HTTPException(404, "That product is gone. Someone may have removed it.")
    return found[0]


def read_sections(con) -> list:
    return [dict(x) for x in con.execute("SELECT id, name FROM sections ORDER BY position, id")]


def link_barcode(con, product_id: int, code: str) -> None:
    owner = con.execute("SELECT p.id, p.name FROM barcodes b JOIN products p ON p.id = b.product_id WHERE b.code = ?", (code,)).fetchone()
    if owner and owner["id"] != product_id:
        raise HTTPException(409, f"That barcode is already on {owner['name']}.")
    con.execute("INSERT OR IGNORE INTO barcodes (code, product_id) VALUES (?, ?)", (code, product_id))


def install_shelf(app: FastAPI, db: Database, store: PhotoStore) -> None:
    read = APIRouter()
    change = APIRouter(prefix="/api", dependencies=[Depends(from_our_page)])

    @read.get("/api/shelf")
    def shelf():
        with db.connect() as con:
            places = [dict(x) for x in con.execute("SELECT id, name FROM locations ORDER BY position, id")]
            return {"sections": read_sections(con), "locations": places, "products": read_products(con)}

    @read.get("/photos/{photo_id}/{size}")
    def photo(photo_id: int, size: Literal["full", "thumb"]):
        with db.connect() as con:
            row = con.execute("SELECT file FROM photos WHERE id = ?", (photo_id,)).fetchone()
        path = store.path(row["file"], size) if row else None
        if not path or not path.exists():
            raise HTTPException(404, "No such photo.")
        return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=31536000, immutable"})

    # --- products ---

    @change.post("/products", status_code=201)
    def add_product(p: NewProduct):
        values = p.model_dump(exclude={"barcode"})
        with db.connect() as con:
            if values["location_id"] is None:
                values["location_id"] = con.execute("SELECT id FROM locations ORDER BY position, id LIMIT 1").fetchone()["id"]
            if values["level"] != "order":
                values["order_quantity"] = ""
            values["created_at"] = values["updated_at"] = now()
            try:
                made = con.execute(f"INSERT INTO products ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", tuple(values.values()))
            except sqlite3.IntegrityError:
                raise HTTPException(422, "Pick a section.")
            if p.barcode:
                link_barcode(con, made.lastrowid, p.barcode)
            return one_product(con, made.lastrowid)

    @change.patch("/products/{product_id}")
    def change_product(product_id: int, p: ProductChange):
        values = p.model_dump(exclude_unset=True)
        if values.get("level", "order") != "order":
            values["order_quantity"] = ""  # off the order list: next time starts fresh
        with db.connect() as con:
            one_product(con, product_id)
            if values:
                values["updated_at"] = now()
                try:
                    con.execute(f"UPDATE products SET {', '.join(k + ' = ?' for k in values)} WHERE id = ?", (*values.values(), product_id))
                except sqlite3.IntegrityError:
                    raise HTTPException(422, "Pick a section.")
            return one_product(con, product_id)

    @change.delete("/products/{product_id}")
    def remove_product(product_id: int):
        with db.connect() as con:
            files = [x["file"] for x in con.execute("SELECT file FROM photos WHERE product_id = ?", (product_id,))]
            con.execute("DELETE FROM products WHERE id = ?", (product_id,))
        for f in files:
            store.delete(f)
        return {"ok": True}

    # --- barcodes ---

    @change.post("/products/{product_id}/barcodes", status_code=201)
    def add_barcode(product_id: int, b: Barcode):
        with db.connect() as con:
            one_product(con, product_id)
            link_barcode(con, product_id, b.code)
            return one_product(con, product_id)

    @change.post("/products/{product_id}/barcodes/remove")
    def remove_barcode(product_id: int, b: Barcode):
        with db.connect() as con:
            con.execute("DELETE FROM barcodes WHERE code = ? AND product_id = ?", (b.code, product_id))
            return one_product(con, product_id)

    # --- photos ---

    @change.post("/products/{product_id}/photos", status_code=201)
    async def add_photo(product_id: int, request: Request):
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_BYTES:
                raise HTTPException(413, "That picture is too big (over 40 MB).")

        def save():
            with db.connect() as con:
                one_product(con, product_id)
            try:
                file = store.save(bytes(data))
            except BadPhoto as e:
                raise HTTPException(422, str(e))
            try:
                with db.connect() as con:
                    con.execute("INSERT INTO photos (product_id, file, position, created_at) SELECT ?, ?, COALESCE(MAX(position), 0) + 1, ? FROM photos WHERE product_id = ?",
                                (product_id, file, now(), product_id))
                    return one_product(con, product_id)
            except BaseException:
                store.delete(file)
                raise
        return await run_in_threadpool(save)

    def find_photo(con, photo_id):
        row = con.execute("SELECT product_id, file FROM photos WHERE id = ?", (photo_id,)).fetchone()
        if not row:
            raise HTTPException(404, "That photo is gone.")
        return row

    @change.post("/photos/{photo_id}/cover")
    def make_cover(photo_id: int):
        with db.connect() as con:
            row = find_photo(con, photo_id)
            con.execute("UPDATE photos SET position = (SELECT MIN(position) FROM photos WHERE product_id = ?) - 1 WHERE id = ?", (row["product_id"], photo_id))
            return one_product(con, row["product_id"])

    @change.delete("/photos/{photo_id}")
    def remove_photo(photo_id: int):
        with db.connect() as con:
            row = find_photo(con, photo_id)
            con.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
            left = one_product(con, row["product_id"])
        store.delete(row["file"])
        return left

    # --- sections ---

    def save_section(sql, args):
        with db.connect() as con:
            try:
                if not con.execute(sql, args).rowcount:
                    raise HTTPException(404, "That section is gone.")
            except sqlite3.IntegrityError:
                raise HTTPException(409, "There's already a section with that name.")
            return read_sections(con)

    @change.post("/sections", status_code=201)
    def add_section(s: SectionName):
        return save_section("INSERT INTO sections (name, position) SELECT ?, COALESCE(MAX(position), 0) + 1 FROM sections", (s.name,))

    @change.patch("/sections/{section_id}")
    def rename_section(section_id: int, s: SectionName):
        return save_section("UPDATE sections SET name = ? WHERE id = ?", (s.name, section_id))

    @change.put("/sections/order")
    def order_sections(order: SectionOrder):
        with db.connect() as con:
            if sorted(order.ids) != sorted(x["id"] for x in read_sections(con)):
                raise HTTPException(409, "The sections changed. Try again.")
            con.executemany("UPDATE sections SET position = ? WHERE id = ?", [(n, i) for n, i in enumerate(order.ids)])
            return read_sections(con)

    app.include_router(read)
    app.include_router(change)
