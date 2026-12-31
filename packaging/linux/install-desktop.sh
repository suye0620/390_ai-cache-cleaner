#!/bin/sh
# Install for this user; the graphical session need not have ~/.local/bin on PATH.
set -eu
cd "$(dirname "$0")"
bin="$HOME/.local/bin"
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
icons="$data/icons/hicolor/scalable/apps"
mkdir -p "$bin" "$data/applications" "$icons"
for target in "$bin/prune" "$icons/prune.svg" "$data/applications/prune.desktop"; do
    if [ -e "$target" ] || [ -L "$target" ]; then
        printf 'Already exists: %s\n' "$target" >&2
        exit 1
    fi
done
install -m 755 prune "$bin/prune"
install -m 644 mark.svg "$icons/prune.svg"
# Emit the absolute executable as one quoted freedesktop Exec argument.
awk -v path="$bin/prune" '/^Exec=/ {print "Exec=\"" path "\""; next} {print}' \
  prune.desktop > "$data/applications/prune.desktop"
printf 'Installed %s and a desktop menu entry.\n' "$bin/prune"
