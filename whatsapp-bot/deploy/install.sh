#!/usr/bin/env bash
# Installs a new bot version on the VM, or puts the previous one back.
# Run as root by .github/workflows/deploy-bot.yml (or by hand):
#
#   sudo bash install.sh <dir> <tag>          install index.js, package.json, package-lock.json
#                                             from <dir>; <tag> names this install (the run id)
#   sudo bash install.sh --rollback <tag>     restore the version that install <tag> replaced
#
# The tag makes a rollback undo only its own install: if install <tag> never got
# as far as saving the running version, there is nothing of its to undo.
#
# Only the code and node_modules change. .env and auth_state/ (the WhatsApp
# login) are never touched, so the bot reconnects without a new QR scan.
set -euo pipefail

APP=/opt/refurbish-bot
PREV=/opt/refurbish-bot.prev
FILES=(index.js package.json package-lock.json)

restart() {
  chown -R refurbish: "$APP"
  systemctl restart refurbish-bot
}

if [[ "${1:-}" == "--rollback" ]]; then
  TAG="${2:?usage: install.sh --rollback <tag>}"
  if [[ "$(cat "$PREV/.tag" 2>/dev/null)" != "$TAG" ]]; then
    echo "Install $TAG changed nothing; no rollback needed."
    exit 0
  fi
  for file in "${FILES[@]}"; do cp "$PREV/$file" "$APP/$file"; done
  rm -rf "$APP/node_modules"
  cp -a "$PREV/node_modules" "$APP/node_modules"
  restart
  echo "Rolled back to $(sha256sum "$APP/index.js" | cut -c1-12)."
  exit 0
fi

SRC="${1:?usage: install.sh <dir> <tag> | --rollback <tag>}"
TAG="${2:?usage: install.sh <dir> <tag>}"
for file in "${FILES[@]}"; do
  # A missing or empty file means the copy failed: install nothing (troubleshoot.md 2026-12-05).
  [[ -s "$SRC/$file" ]] || { echo "Missing $SRC/$file; nothing installed." >&2; exit 1; }
done

# Keep what is running now, for --rollback.
rm -rf "$PREV"
mkdir -p "$PREV"
for file in "${FILES[@]}"; do cp -a "$APP/$file" "$PREV/$file"; done
cp -a "$APP/node_modules" "$PREV/node_modules"
echo "$TAG" > "$PREV/.tag"

for file in "${FILES[@]}"; do cp "$SRC/$file" "$APP/$file"; done
(cd "$APP" && npm ci --omit=dev --no-audit --no-fund)
restart
echo "Installed $(sha256sum "$APP/index.js" | cut -c1-12)."
