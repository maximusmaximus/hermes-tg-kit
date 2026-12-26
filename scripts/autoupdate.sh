#!/usr/bin/env bash
# Generic rollback-safe git fast-forward auto-updater for Hermes agent repos.
set -euo pipefail

REPO_DIR="${1:-$(pwd)}"
BRANCH="${HERMES_UPDATE_BRANCH:-main}"
TEST_CMD="${HERMES_TEST_CMD:-python3 -m unittest discover -s tests}"
RESTART_SCRIPT="${HERMES_SAFE_RESTART_SCRIPT:-}"
FORCE_SYNC=0
NO_RESTART=0

shift || true
while [[ $# -gt 0 ]]; do
  case "$1" in
    --force-sync) FORCE_SYNC=1; shift ;;
    --no-restart) NO_RESTART=1; shift ;;
    --branch) BRANCH="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

cd "$REPO_DIR"
OLD_REV="$(git rev-parse HEAD)"
git fetch origin "$BRANCH" --quiet
NEW_REV="$(git rev-parse "origin/$BRANCH")"

if [ "$OLD_REV" = "$NEW_REV" ] && [ "$FORCE_SYNC" -eq 0 ]; then
  echo "Already up to date at $(git rev-parse --short HEAD)"
  exit 0
fi

git merge --ff-only "origin/$BRANCH"
if ! eval "$TEST_CMD"; then
  echo "Tests failed on $NEW_REV — rolling back to $OLD_REV" >&2
  git reset --hard "$OLD_REV"
  exit 1
fi

echo "Updated cleanly: $(git rev-parse --short "$OLD_REV") -> $(git rev-parse --short "$NEW_REV")"
if [ "$NO_RESTART" -eq 0 ] && [ -n "$RESTART_SCRIPT" ] && [ -x "$RESTART_SCRIPT" ]; then
  bash "$RESTART_SCRIPT" --reason "autoupdate"
fi
