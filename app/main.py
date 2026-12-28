"""SheepShed: small parts inventory with pictures, Full / Half / Order.

Started with `uvicorn --factory app.main:create_app`, so importing this file never touches the data folder.
"""
import json
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.templating import Jinja2Templates

from app.auth import AuthSettings, install_auth
from app.db import Database

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Jinja2Templates(directory=str(ROOT / "templates"))
STATIC = {"manifest.webmanifest": "application/manifest+json", "shed.svg": "image/svg+xml",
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


def create_app(settings=None, data_dir=None) -> FastAPI:
    db = Database(data_dir or os.environ.get("DATA_DIR", "data"))
    db.prepare()
    build = build_info()

    app = FastAPI(title="SheepShed", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db = db
    install_auth(app, settings or AuthSettings.from_env())

    @app.get("/health")
    def health() -> dict:
        with db.connect() as con:  # unhealthy if the database can't be read
            con.execute("SELECT 1 FROM sections LIMIT 1").fetchone()
        return {"status": "ok", **build}

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        ctx = {"email": request.state.user, "initial": request.state.user[:1].upper(), "version": build["version"]}
        return TEMPLATES.TemplateResponse(request, "index.html", ctx)

    for fname, mime in STATIC.items():
        def serve(f=fname, m=mime):
            return FileResponse(ROOT / "static" / f, media_type=m)
        app.add_api_route("/" + fname, serve, methods=["GET"], include_in_schema=False)
    return app
