#!/bin/sh
# Runs SheepShed and keeps it on GitHub main. With GITHUB_TOKEN set (read-only, SheepShed repo only), every SYNC_SECONDS
# it checks the branch; when it has moved it clones it into a spare folder and runs the tests there. Only if they pass
# does it back up the database, swap the new version in and restart the server. If the new version won't start, the old
# one goes back. No token = runs the image's code. Same idea as SheepGate, plus the backup and the put-back.
REPO_URL="${REPO_URL:-https://github.com/ShepherdSecurity/SheepShed.git}"
EVERY="${SYNC_SECONDS:-300}"
BRANCH="${SYNC_BRANCH:-main}"
SRV="${SRV_DIR:-/srv}"
PORT="${PORT:-8000}"
APP="$SRV/current"
NEXT="$SRV/next"
OLD="$SRV/old"
export DATA_DIR="${DATA_DIR:-/data}"
CRED='!f(){ echo username=x-access-token; echo "password=$GITHUB_TOKEN"; }; f'
cd / || exit 1   # never stand in $APP: the swap moves it

git_auth() { git -c credential.helper="$CRED" "$@"; }
mask() { tr '\n' ' ' | sed "s|${GITHUB_TOKEN:-@@none@@}|***|g"; }

start() { (cd "$APP" && exec python -m uvicorn --factory app.main:create_app --host 0.0.0.0 --port "$PORT") & SERVER=$!; }
stop() { kill "$SERVER" 2>/dev/null; wait "$SERVER" 2>/dev/null; }
answers() {   # is the server up and healthy within 30 seconds?
  n=0
  while [ $n -lt 30 ]; do
    kill -0 "$SERVER" 2>/dev/null || return 1
    curl -fsS -m 3 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && return 0
    n=$((n + 1)); sleep 1
  done
  return 1
}
check() {   # the new version's tests, with a throwaway data folder and none of the live settings or keys
  SCRATCH="$(mktemp -d)"
  (cd "$NEXT" && pip install -q --no-cache-dir -r requirements-dev.txt \
    && env -i PATH="$PATH" HOME="${HOME:-/root}" DATA_DIR="$SCRATCH" python -m pytest -q -p no:cacheprovider)
  RESULT=$?
  rm -rf "$SCRATCH"
  return $RESULT
}
trap 'stop; exit 0' TERM INT

# A swap that was cut off halfway (power loss) leaves only the old folder: put it back.
[ -d "$APP" ] || mv "$OLD" "$APP"
start
if [ -z "$GITHUB_TOKEN" ]; then
  echo "$(date) no GITHUB_TOKEN: running the version in the image, no auto-update"
  wait "$SERVER"; exit $?
fi

RUNNING=""
while true; do
  sleep "$EVERY" & wait $!
  kill -0 "$SERVER" 2>/dev/null || { echo "$(date) server stopped, exiting so Docker restarts it"; exit 1; }
  OUT="$(git_auth ls-remote "$REPO_URL" "refs/heads/$BRANCH" 2>&1)" || { echo "$(date) could not reach GitHub: $(printf '%s' "$OUT" | mask)"; continue; }
  NEW="$(printf '%s\n' "$OUT" | cut -f1 | head -n1)"
  [ -n "$NEW" ] && [ "$NEW" != "$RUNNING" ] || continue
  echo "$(date) $BRANCH is $NEW, building"
  rm -rf "$NEXT"
  OUT="$(git_auth clone -q --depth 1 --branch "$BRANCH" "$REPO_URL" "$NEXT" 2>&1)" || { echo "$(date) could not download it: $(printf '%s' "$OUT" | mask)"; continue; }
  RUNNING="$NEW"   # tried once; a broken commit isn't retried, the next push is
  git -C "$NEXT" log -1 --format='{"commit": "%H", "updatedAt": "%cI"}' > "$NEXT/BUILD.json"
  if ! check; then
    echo "$(date) update checks failed, keeping the running version"
    rm -rf "$NEXT"; continue
  fi
  if ! (cd "$APP" && python -m app.backup); then
    echo "$(date) database backup failed, keeping the running version"
    rm -rf "$NEXT"; continue
  fi
  stop
  rm -rf "$OLD" && mv "$APP" "$OLD" && mv "$NEXT" "$APP"
  start
  if answers; then
    echo "$(date) now running $NEW"
    rm -rf "$OLD"
  else
    echo "$(date) $NEW would not start, putting the old version back"
    stop
    rm -rf "$APP" && mv "$OLD" "$APP"
    start
  fi
done
