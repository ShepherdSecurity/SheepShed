# CLAUDE.md: SheepShed

Shepherd Security's small parts inventory (cable, connectors, J-hooks, screws): a picture of each product in its section, marked **Full / Half / Order**, plus an order list. Python + FastAPI + SQLite, `pytest`, Docker on MainServer at sheepshed.fd-fantasy.com (port 8093), self-updates from `main`. Bruce uses it on a Galaxy Fold, folded and open.

## Source of truth
- The Shepherd Security vault (`C:\Obsidian\Shepherd Security`) holds the spec: `Roadmap/Coding Queue.md`, the lines ending `→ SheepShed`. If this repo and the vault disagree, the vault wins. Design decisions are Bruce's: draft options, never decide.
- Code to-dos live only in that Coding Queue. The Clerk turns them into Issues here.

## Rules
- **Never commit secrets**: no `.env`, tokens or keys. The `.example` files list names only. Keys live in Keeper.
- `pytest` runs every test with no network (fakes for Google and the AI) and only in temp folders, never the live `/data`. The self-updater runs these tests on MainServer next to the real data.
- **Database changes only add.** Append a new entry to `MIGRATIONS` in `app/db.py`; never edit one that has shipped, and never drop or rename a table or column. The updater can put the previous version back, and it must still work on the same database.
- Importing `app.main` must not touch the data folder (uvicorn starts it with `--factory`).
- Only `/health` and `/auth/*` are open without signing in.
- Nothing the AI says is saved or shown as a match without Bruce's tap, and what it isn't sure of is marked.
- Bruce doesn't want to type. Buttons are at least 44 px tall and one tap saves.

## Layout
`app/main.py` (pages), `app/auth.py` + `logic/auth_rules.py` (Google sign-in, copied from SheepGate), `app/db.py` (database, upgrades, backups), `app/shelf.py` (products, photos, sections as JSON), `app/photos.py` (resizing; pictures live in `/data/photos`), `app/ai.py` (every AI call: prompts, budget, cost log), `app/scan.py` (snap or scan to add), `app/receipts.py` + `logic/receipts.py` (Last ordered: receipts to purchases; the file is never kept), `app/webpics.py` (the only code that fetches web pages; keep its address checks), `static/zxing-*` (barcode reader for browsers without one, zxing-wasm 3.1.9, MIT), `templates/index.html` + `static/app.js` + `static/app.css` (the screen; draw data with text nodes, never as HTML), `deploy/docker/` (`entrypoint.sh` is the self-updater), `tests/`.

## Git (Workshop)
- **GitHub Issues are the starting point for all code work.** If someone asks for code that has no Issue, add it to the vault's Coding Queue first (ending `→ SheepShed`) and say so.
- Minions never push to `main`. Push finished work to `claude/test/<N>-<slug>` with `Closes #N` (or `Part of #N`) in the last commit message; the Test Bench runs `pytest` and commits green branches into `main`.
- Plain-English commit messages.

## Unfinished work: flag it for the Workshop
Before ending any session with unfinished work, add or update a row in `C:\Obsidian\FD AI System\In Progress.md`: date, who, project (**SheepShed**), task, branch, the files or folders being changed, and the next step. Push the branch too. Remove the row when the work is merged or dropped. If the vault isn't reachable, end the reply with an "In Progress update needed" line for Bruce.
