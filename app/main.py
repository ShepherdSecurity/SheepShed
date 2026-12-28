"""SheepShed: small parts inventory with pictures, Full / Half / Order.

Started with `uvicorn --factory app.main:create_app`, so importing this file never touches the data folder.
"""
import hashlib
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates

from app.ai import Ai, AiSettings
from app.android import install_android, start_fetching
from app.auth import AuthSettings, install_auth
from app.db import Database
from app.photos import PhotoStore
from app.receipts import install_receipts
from app.scan import install_scan
from app.shelf import install_shelf

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))
STATIC = {"manifest.webmanifest": "application/manifest+json", "shed.svg": "image/svg+xml",
          "app.js": "text/javascript", "android.js": "text/javascript", "app.css": "text/css",
          "zxing-reader.js": "text/javascript", "zxing_reader.wasm": "application/wasm",
          "icon-192.png": "image/png", "icon-512.png": "image/png", "apple-touch-icon.png": "image/png"}


def build_info(root: Path = ROOT) -> dict:
    """What /health reports. BUILD.json is written by the self-updater: the running commit and its date."""
    info = {"version": (root / "VERSION").read_text(encoding="utf-8").strip()}
    try:
        built = json.loads((root / "BUILD.json").read_text(encoding="utf-8"))
        info.update({k: built[k] for k in ("commit", "updatedAt") if built.get(k)})
    except (OSError, ValueError):
        pass
    return info


def create_app(settings=None, data_dir=None, ai_settings=None, get_page=None) -> FastAPI:
    db = Database(data_dir or os.environ.get("DATA_DIR", "data"))
    db.prepare()
    build = build_info()
    # Changes whenever the script or styles do, so a phone never runs old ones after an update.
    assets = hashlib.sha256(b"".join((ROOT / "static" / f).read_bytes() for f in ("app.js", "app.css", "android.js"))).hexdigest()[:12]

    android_dir = db.data_dir / "android"

    @asynccontextmanager
    async def lifespan(_app):
        stop = start_fetching(android_dir, os.environ.get("GITHUB_TOKEN", ""))
        yield
        stop()

    app = FastAPI(title="SheepShed", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.db = db
    install_auth(app, settings or AuthSettings.from_env())
    install_android(app, android_dir)
    install_shelf(app, db, PhotoStore(db.data_dir / "photos"))
    ai = Ai(ai_settings or AiSettings.from_env(), db)
    install_scan(app, db, ai, get_page)
    install_receipts(app, db, ai)

    @app.get("/health")
    def health() -> dict:
        with db.connect() as con:  # unhealthy if the database can't be read
            con.execute("SELECT 1 FROM sections LIMIT 1").fetchone()
        return {"status": "ok", **build}

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        ctx = {"email": request.state.user, "initial": request.state.user[:1].upper(), "version": build["version"], "assets": assets}
        return TEMPLATES.TemplateResponse(request, "index.html", ctx)

    for fname, mime in STATIC.items():
        def serve(f=fname, m=mime):
            return FileResponse(ROOT / "static" / f, media_type=m)
        app.add_api_route("/" + fname, serve, methods=["GET"], include_in_schema=False)
    return app
