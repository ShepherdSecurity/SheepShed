"""Snap or scan to add: what the screen asks the AI for. Nothing here saves a product; Bruce does that on the review screen."""
import base64
import binascii
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.ai import Ai, AiProblem
from app.db import Database
from app.photos import BadPhoto, shrink
from app.shelf import Code, Text, from_our_page, read_products, read_sections
from app.webpics import fetch, pictures

Photo = Annotated[str, Field(max_length=8_000_000)]  # base64; the phone has already shrunk it


class Snap(BaseModel):
    photos: list[Photo] = Field(max_length=6)
    barcode: Optional[Code] = None


class Wanted(BaseModel):
    name: Text = ""
    brand: Text = ""
    part_number: Text = ""
    barcode: Optional[Code] = None


def install_scan(app: FastAPI, db: Database, ai: Ai, get_page=None) -> None:
    api = APIRouter(prefix="/api/ai", dependencies=[Depends(from_our_page)])

    @app.exception_handler(AiProblem)
    async def say_so(_request, e: AiProblem):
        return JSONResponse({"detail": str(e)}, status_code=e.status)

    @api.get("/status")
    def status():
        return ai.status()

    @api.post("/read")
    def read(snap: Snap):
        if not snap.photos and not snap.barcode:
            raise HTTPException(422, "Take a photo first.")
        try:
            photos = [shrink(base64.b64decode(p, validate=True))[0] for p in snap.photos]
        except (BadPhoto, binascii.Error) as e:
            raise HTTPException(422, str(e) if isinstance(e, BadPhoto) else "Couldn't read that picture.")
        with db.connect() as con:
            sections, products = read_sections(con), read_products(con)
        return {"items": ai.read(photos, snap.barcode or "", sections, products)}

    @api.post("/pictures")
    def find_pictures(want: Wanted):
        what = want.model_dump()
        if not any(what.values()):
            raise HTTPException(422, "Give it a name first.")
        with db.connect() as con:
            sections = read_sections(con)
        _, pages = ai.look_up(what, sections)
        return {"pictures": [{"site": p["site"], "jpeg": base64.b64encode(p["full"]).decode()} for p in pictures(pages, get=get_page or fetch)]}

    app.include_router(api)
