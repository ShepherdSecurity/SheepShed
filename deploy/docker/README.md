# SheepShed in Docker (MainServer)

Runs SheepShed (https://sheepshed.fd-fantasy.com) as a Docker Compose stack on MainServer, **Docker Desktop, PowerShell**. Published as `127.0.0.1:8093`; the `MainServer` Cloudflare Tunnel reaches it at `localhost:8093`. No cloudflared in this stack.

- Container `sheepshed`, health check on `/health`.
- Settings come from `deploy\docker\sheepshed.env` (never committed).
- The database, product photos and backups live in `/data`, the named volume `sheepshed_data`. Rebuilding or updating never touches it.
- **Self-update:** with `GITHUB_TOKEN` set, the container checks GitHub `main` every `SYNC_SECONDS` (300). It downloads a new version into a spare folder, runs the tests there, backs up the database, then swaps it in. If the tests fail, or the new version won't start, the version you had keeps running and the log says why. Blank `GITHUB_TOKEN` = no updating.

## First time
Steps 1 to 3 are yours. **`Setup-SheepShed.bat`** in the repo's main folder does steps 4 to 6: it makes the settings file with its own `SESSION_SECRET`, opens it for you to fill in, then builds, starts and checks it. In PowerShell on MainServer:
```powershell
git clone https://github.com/ShepherdSecurity/SheepShed.git "C:\Github Clones\SheepShed"
& "C:\Github Clones\SheepShed\Setup-SheepShed.bat"
```
It's safe to run again, for example to add a key later. By hand:

1. **GitHub token:** a fine-grained token for the SheepShed repo only, **Contents: Read-only**. Save it in Keeper.
2. **Google Cloud:** add `https://sheepshed.fd-fantasy.com` to the SheepImages OAuth web client's **Authorized JavaScript origins**.
3. **Cloudflare:** on the `MainServer` tunnel add the public hostname `sheepshed.fd-fantasy.com` → `http://localhost:8093`.
4. **Get the code and make the settings file:**
   ```powershell
   cd "C:\Github Clones"
   git clone https://github.com/ShepherdSecurity/SheepShed.git
   cd SheepShed\deploy\docker
   copy sheepshed.env.example sheepshed.env
   notepad sheepshed.env
   ```
   If the folder is already there, use `git -C SheepShed pull` instead of the clone line. Fill in SheepImages' Google client ID and secret (Keeper), your shepherdsecurity.mn address in `ALLOWED_EMAILS`, the GitHub token, and a long random `SESSION_SECRET`. This makes one:
   ```powershell
   $b = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [Convert]::ToBase64String($b)
   ```
5. **Start:** `docker compose up -d --build`
6. **Check:** `docker ps --filter name=sheepshed` says `healthy`. Open https://sheepshed.fd-fantasy.com on your phone, sign in, then use "Add to Home screen".

## Turn on the AI (snap or scan to add)
1. At https://console.anthropic.com make a workspace just for SheepShed, set its **monthly spend limit to $10**, and create an API key in it. Save the key in Keeper.
2. Put it in `sheepshed.env` as `ANTHROPIC_API_KEY=`. If your file is from before this was added, also add `AI_MODEL=claude-haiku-5-5` and `AI_BUDGET_USD=10`.
3. `docker compose up -d`

SheepShed also keeps its own count and stops the AI at `AI_BUDGET_USD` for the month. The menu (your initial, top right) shows what's been spent. Without a key, scanning a known barcode, photos and typing all still work.

## Everyday
- Logs: `docker logs --tail 100 sheepshed`. Force an update check: `docker restart sheepshed` (it looks 5 minutes after starting).
- After changing `sheepshed.env`: `docker compose up -d`.
- The updater replaces the app, not the container around it. If `Dockerfile`, `docker-compose.yml` or `entrypoint.sh` change, run `git pull` and then `docker compose up -d --build`.

## Backups
The database is copied to `/data/backups` before every update, and the newest 10 are kept. That protects against a bad update, not a dead drive, so copy the whole volume (photos too) somewhere else now and then:
```powershell
docker cp sheepshed:/data "$HOME\Desktop\sheepshed-backup"
```
**Put one back** (this replaces what's there now; use a file name from the list):
```powershell
docker exec sheepshed ls /data/backups
docker compose stop
docker run --rm -v sheepshed_data:/data python:3.12-slim cp /data/backups/FILE-NAME.db /data/sheepshed.db
docker compose start
```

## Rollback
To pin a version: blank `GITHUB_TOKEN` in `sheepshed.env`, `git checkout` the commit you want, then `docker compose up -d --build`. `docker compose down` stops it and keeps the data. **Never add `-v` to that command: it deletes the data.**
