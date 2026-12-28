# SheepShed

Shepherd Security's small parts inventory: a picture of each product in its section, marked Full, Half or Order. Python + FastAPI + SQLite, phone first, in Docker on MainServer at sheepshed.fd-fantasy.com.

Spec: Shepherd Security vault, `Roadmap/Coding Queue.md`, lines ending `→ SheepShed`.

## Layout
`app/` (FastAPI: sign-in, pages, database), `logic/` (pure rules), `templates/`, `static/` (manifest, icons), `android/` (the Android app, see its README), `deploy/docker/` (Compose, self-updater and README for MainServer), `tests/` (`pytest`, no network).

## Run it
Tests: `pip install -r requirements-dev.txt && python -m pytest`. On MainServer: `deploy/docker/README.md`.
