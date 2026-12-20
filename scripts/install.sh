#!/usr/bin/env bash
# Copy OpenSRE skills into an agent skills directory.
# Usage: scripts/install.sh [--target DIR] [--group core|security] [--force]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TARGET="${HOME}/.claude/skills"
GROUP=""
FORCE=0

while [ $# -gt 0 ]; do
  case "$1" in
    --target) TARGET="$2"; shift 2 ;;
    --group)  GROUP="$2"; shift 2 ;;
    --force)  FORCE=1; shift ;;
    -h|--help) sed -n '2,3p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

# Read "name group" pairs from catalog.yaml without needing PyYAML.
skills=$(awk '
  /^[[:space:]]*- name:/ { name=$3 }
  /^[[:space:]]*group:/  { print name, $2 }
' "$ROOT/catalog.yaml")

mkdir -p "$TARGET"
installed=0
while read -r name group; do
  [ -z "$name" ] && continue
  if [ -n "$GROUP" ] && [ "$group" != "$GROUP" ]; then continue; fi
  src="$ROOT/skills/$name"
  dest="$TARGET/$name"
  if [ -d "$dest" ] && ! diff -rq "$src" "$dest" >/dev/null 2>&1 && [ "$FORCE" -ne 1 ]; then
    echo "skip  $name (installed copy differs; use --force to overwrite)"
    continue
  fi
  rm -rf "$dest"
  cp -R "$src" "$dest"
  echo "ok    $name"
  installed=$((installed + 1))
done <<< "$skills"

echo "Installed $installed skill(s) into $TARGET"
