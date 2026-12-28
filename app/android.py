"""The Android app's download files, and fetching the newest build from GitHub Releases.

Only /android/SheepShed.apk and /android/version.json are served, to signed-in users. With GITHUB_TOKEN set (the
self-updater's read-only token) the newest `android-vX.Y.Z` release is copied into <data>/android at startup and every
30 minutes. If GitHub can't be reached the last good copy stays.
"""
import json
import logging
import os
import re
import threading
from pathlib import Path

import requests
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

APK = "SheepShed.apk"
REPO = "ShepherdSecurity/SheepShed"
EVERY = 30 * 60
log = logging.getLogger("uvicorn.error")


def version_key(v: str) -> tuple:
    return tuple(int(x) for x in v.split("."))


def pick_newest(releases: list):
    """(version, asset) of the highest published android-v release that carries the APK, or None."""
    found = []
    for r in releases:
        m = re.fullmatch(r"android-v(\d+\.\d+\.\d+)", r.get("tag_name") or "")
        asset = next((a for a in r.get("assets") or [] if a.get("name") == APK), None)
        if m and asset and not r.get("draft"):
            found.append((m.group(1), asset))
    return max(found, key=lambda f: version_key(f[0]), default=None)


def installed(folder: Path) -> str:
    try:
        return json.loads((folder / "version.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return ""


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def fetch_release(folder: Path, token: str, get=requests.get) -> bool:
    """One check. True when a newer APK was saved. Never raises."""
    try:
        headers = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json"}
        r = get(f"https://api.github.com/repos/{REPO}/releases?per_page=30", headers=headers, timeout=30)
        r.raise_for_status()
        best = pick_newest(r.json())
        if not best:
            return False
        version, asset = best
        have = installed(folder)
        if have and version_key(version) <= version_key(have):
            return False
        # requests drops the token when GitHub redirects the download to its storage host.
        d = get(asset["url"], headers={**headers, "Accept": "application/octet-stream"}, timeout=120)
        d.raise_for_status()
        if not d.content or (asset.get("size") and len(d.content) != asset["size"]):
            raise ValueError("the download is the wrong size")
        folder.mkdir(parents=True, exist_ok=True)
        _write(folder / APK, d.content)
        ma, mi, pa = version_key(version)
        _write(folder / "version.json", json.dumps({"version": version, "code": ma * 10000 + mi * 100 + pa}).encode())
        log.info("Android app %s downloaded", version)
        return True
    except Exception as e:
        log.warning("Android update check failed, keeping the last copy: %s", str(e).replace(token, "***"))
        return False


def start_fetching(folder: Path, token: str):
    """Check now and every 30 minutes in the background. Returns a function that stops it; no token = nothing."""
    stop = threading.Event()
    if token:
        def loop():
            while not stop.is_set():
                fetch_release(folder, token)
                stop.wait(EVERY)
        threading.Thread(target=loop, daemon=True).start()
    return stop.set


def install_android(app: FastAPI, folder: Path) -> None:
    for name, mime in ((APK, "application/vnd.android.package-archive"), ("version.json", "application/json")):
        def serve(n=name, m=mime):
            if not (folder / n).is_file():
                raise HTTPException(404, "The Android app isn't on the server yet.")
            return FileResponse(folder / n, media_type=m, filename=n if n == APK else None, headers={"Cache-Control": "no-store"})
        app.add_api_route("/android/" + name, serve, methods=["GET"], include_in_schema=False)
