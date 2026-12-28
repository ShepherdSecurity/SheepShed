"""Last ordered: a receipt or order confirmation becomes a purchase on each product. The picture or PDF is never kept."""
import base64
import binascii
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Optional
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.ai import Ai
from app.db import Database
from app.photos import BadPhoto, shrink
from app.shelf import Text, from_our_page, now, one_product, read_products
from logic.receipts import cents, count, day, match, words

MAX_PDF = 4_500_000


def web_link(url: str) -> str:
    """Only a plain https address becomes a Reorder link."""
    try:
        u = urlsplit((url or "").strip())
        ok = u.scheme == "https" and "." in (u.hostname or "") and not u.username and len(url) <= 500 and url.isprintable() and " " not in url.strip()
    except ValueError:
        ok = False
    return url.strip() if ok else ""


class Receipt(BaseModel):
    pages: list[Annotated[str, Field(max_length=8_000_000)]] = Field(max_length=8)  # base64 pictures
    pdf: Annotated[str, Field(max_length=8_000_000)] = ""


class Line(BaseModel):
    product_id: int
    text: Text = ""
    quantity: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] = ""
    unit_price_cents: Optional[int] = Field(None, ge=0, le=100_000_000)
    url: Annotated[str, Field(max_length=500), AfterValidator(web_link)] = ""


class Order(BaseModel):
    vendor: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    bought_on: date
    order_number: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    lines: list[Line] = Field(min_length=1, max_length=100)
    again: bool = False  # he's seen the "already saved" warning


def saved_before(con, vendor: str, order_number: str, bought_on: str, lines: list) -> str:
    """The date this order was already saved with, or "". By order number; without one, the same thing at the same price that day."""
    if order_number:
        row = con.execute("SELECT bought_on FROM purchases WHERE order_number = ? COLLATE NOCASE AND vendor = ? COLLATE NOCASE LIMIT 1", (order_number, vendor)).fetchone()
        return row["bought_on"] if row else ""
    for product_id, price in lines:
        if con.execute("SELECT 1 FROM purchases WHERE product_id = ? AND unit_price_cents IS ? AND bought_on = ? AND vendor = ? COLLATE NOCASE",
                       (product_id, price, bought_on, vendor)).fetchone():
            return bought_on
    return ""


def install_receipts(app: FastAPI, db: Database, ai: Ai) -> None:
    api = APIRouter(prefix="/api", dependencies=[Depends(from_our_page)])

    @api.post("/ai/receipt")
    def read(receipt: Receipt):
        """What the receipt says and which product each line looks like. Saves nothing."""
        try:
            pdf = base64.b64decode(receipt.pdf, validate=True)
            pictures = [] if pdf else [shrink(base64.b64decode(p, validate=True))[0] for p in receipt.pages]
        except BadPhoto as e:
            raise HTTPException(422, str(e))
        except binascii.Error:
            raise HTTPException(422, "Couldn't read that file.")
        if pdf and (not pdf.startswith(b"%PDF") or len(pdf) > MAX_PDF):
            raise HTTPException(422, "That PDF is too big. Screenshot the order instead." if len(pdf) > MAX_PDF else "Couldn't read that PDF.")
        if not pdf and not pictures:
            raise HTTPException(422, "Add the receipt first.")
        with db.connect() as con:
            products = read_products(con)
            vendors = [x[0] for x in con.execute("SELECT vendor FROM purchases WHERE vendor != '' UNION SELECT vendor FROM products WHERE vendor != '' LIMIT 100")]
        got = ai.read_receipt(pictures, pdf, products, vendors)
        today = datetime.now(timezone.utc).date()
        out = {"vendor": got["vendor"], "bought_on": day(got["date"], today), "order_number": got["order_number"], "lines": [], "saved_before": ""}
        with db.connect() as con:
            remembered = {x["line"]: x["product_id"] for x in con.execute("SELECT line, product_id FROM receipt_lines WHERE vendor = ?", (words(out["vendor"]),))}
            for x in got["lines"]:
                product_id, sure = match(x, products, remembered, x["same_as"] if x["stock"] else None)
                quantity, price, unsure = count(x["quantity"]), cents(x["unit_price"]), x["unsure"]
                if price is None and quantity and cents(x["line_total"]) is not None:
                    price, unsure = round(cents(x["line_total"]) / quantity), unsure + ["unit_price"]
                out["lines"].append({"text": x["text"], "name": x["name"], "part_number": x["part_number"], "quantity": str(quantity or ""),
                                     "unit_price_cents": price, "url": web_link(x["url"]), "product_id": product_id, "sure": sure, "unsure": unsure})
            out["saved_before"] = saved_before(con, out["vendor"], out["order_number"], out["bought_on"],
                                               [(x["product_id"], x["unit_price_cents"]) for x in out["lines"] if x["product_id"]])
        return out

    @api.post("/receipts", status_code=201)
    def save(order: Order):
        """Bruce's Save: a purchase per ticked line, and those products are Full again."""
        bought_on = order.bought_on.isoformat()
        if not day(bought_on, datetime.now(timezone.utc).date()):
            raise HTTPException(422, "Check the date.")
        with db.connect() as con:
            con.execute("BEGIN IMMEDIATE")  # so a double tap can't save it twice
            before = saved_before(con, order.vendor, order.order_number, bought_on, [(x.product_id, x.unit_price_cents) for x in order.lines])
            if before and not order.again:
                raise HTTPException(409, f"This order looks like it's already saved ({before}).")
            for x in order.lines:
                one_product(con, x.product_id)
                last = con.execute("SELECT MAX(bought_on) FROM purchases WHERE product_id = ?", (x.product_id,)).fetchone()[0]
                url = x.url  # no link on this receipt: keep the one we had from the same place
                if not url:
                    had = con.execute("SELECT url FROM purchases WHERE product_id = ? AND vendor = ? COLLATE NOCASE AND url != '' ORDER BY bought_on DESC, id DESC", (x.product_id, order.vendor)).fetchone()
                    url = had["url"] if had else ""
                con.execute("INSERT INTO purchases (product_id, vendor, bought_on, quantity, unit_price_cents, order_number, url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (x.product_id, order.vendor, bought_on, x.quantity, x.unit_price_cents, order.order_number, url, now()))
                con.execute("UPDATE products SET level = 'full', order_quantity = '', updated_at = ? WHERE id = ?", (now(), x.product_id))
                if not last or bought_on >= last:  # the order list goes by where the newest one came from
                    con.execute("UPDATE products SET vendor = ? WHERE id = ?", (order.vendor, x.product_id))
                if words(x.text):
                    con.execute("INSERT OR REPLACE INTO receipt_lines (vendor, line, product_id) VALUES (?, ?, ?)", (words(order.vendor), words(x.text), x.product_id))
            return {"products": [one_product(con, i) for i in dict.fromkeys(x.product_id for x in order.lines)]}

    @api.delete("/purchases/{purchase_id}")
    def remove(purchase_id: int):
        with db.connect() as con:
            row = con.execute("SELECT product_id FROM purchases WHERE id = ?", (purchase_id,)).fetchone()
            if not row:
                raise HTTPException(404, "That purchase is gone.")
            con.execute("DELETE FROM purchases WHERE id = ?", (purchase_id,))
            return one_product(con, row["product_id"])

    app.include_router(api)
