#!/usr/bin/env bash
# Render the app icons (PNG) from src/mriaka/static/icons/icon-lavra.svg with headless Chromium.
# Run it again after a change of the SVG; the PNG files are committed, CI does not render them.
#
# A new icon design gets new file names (here, in the manifest, base.html.j2 and PRECACHE_STATIC in build.py):
# browsers and launchers keep an icon by its URL, so a new picture under the old name can stay hidden on a phone.
# Also change "?icon=<name>" in the manifest's start_url: Firefox Android keeps a home-screen shortcut (and its
# icon) by start_url, so a new icon under the old start_url never reaches the home screen (a test checks it).
#
#   scripts/render_icons.sh
#
# Needs Chromium. The snap build can write only under ~/snap/chromium/common, so the profile and the screenshots
# are made there, and the browser gets its own profile folder (a shared profile allows one Chromium at a time).
set -euo pipefail

icons="src/mriaka/static/icons"
chromium="${CHROMIUM:-chromium}"
work="$HOME/snap/chromium/common/mriaka-icons-$$"
mkdir -p "$work"
trap 'rm -rf "$work"' EXIT
cp "$icons/icon-lavra.svg" "$work/icon.svg"

# name size: the files that the manifest and base.html.j2 name.
for spec in "icon-lavra-192.png 192" "icon-lavra-512.png 512" "apple-touch-icon-lavra.png 180"; do
    read -r name size <<<"$spec"
    printf '<!DOCTYPE html><style>html,body{margin:0;background:#101418}img{display:block}</style><img src="icon.svg" width="%s" height="%s">' \
        "$size" "$size" >"$work/page.html"
    timeout 60 "$chromium" --headless --disable-gpu --no-first-run --hide-scrollbars \
        --user-data-dir="$work/profile" --window-size="$size,$size" \
        --screenshot="$work/$name" "file://$work/page.html" >/dev/null 2>&1
    cp "$work/$name" "$icons/$name"
    echo "wrote $icons/$name (${size}x${size})"
done
