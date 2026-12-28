# SheepShed Android app

Capacitor wrapper that loads the live site (`https://sheepshed.fd-fantasy.com`), so web changes reach the phone by themselves. Package `mn.shepherdsecurity.sheepshed`. The web app's `pytest` and Docker image don't use this folder.

- Native Google sign-in (`NativeSignInPlugin.java`): a server auth code goes to `/auth/exchange` with `source: "android"`. Same account rules as the website.
- Camera for the barcode scanner and "Snap a photo". Back closes an open sheet, then leaves the app (`static/android.js`).
- `.github/workflows/android.yml` builds the signed APK and publishes Release `android-vX.Y.Z` (version in `package.json` here; raise it for every change to this folder). Branches get a compile check only.
- The server picks the release up within 30 minutes (`app/android.py`, uses `GITHUB_TOKEN`) and serves `/android/SheepShed.apk` to signed-in users.

## One-time steps (Bruce)
1. GitHub: let the SheepShed repo use the 4 `ANDROID_*` organization secrets (same ones as the other Sheep apps).
2. Google Cloud, same project as the web client: **Credentials → Create client → Android**, package `mn.shepherdsecurity.sheepshed`, the same signing SHA-1 as the other Sheep apps.
3. If the Release didn't build before step 1: GitHub → Actions → **Android app** → **Run workflow**.
4. On the Fold: sign in at sheepshed.fd-fantasy.com, menu → **Get the Android app**, open the download and allow the install.

Build by hand: `cd android && npm ci && npm run sync && ./gradlew assembleRelease`.
