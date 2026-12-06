#!/usr/bin/env bash
# Show the working tree's site on a real phone in seconds, without a commit or a deploy: build the pages and the CSS,
# then serve site/ to the local network. Open the printed address on a phone in the same Wi-Fi.
#
# Usage, from the repository root:  scripts/serve_lan.sh [port]      (default 8000; Ctrl+C stops it)
#
# The phone opens it as a plain http page on a LAN address. A browser runs a service worker only in a secure context
# (https or localhost), so here there is no service worker, no offline copy and no install as an app: the page is
# always the newest build, as in a browser tab. The app mode (standalone, the service worker) is checked on the
# deployed site. The pages use the local site/data (run `uv run python -m mriaka.export` first for fresh data).
set -euo pipefail

port="${1:-8000}"
uv="$(command -v uv || echo "$HOME/.local/bin/uv")"

"$uv" run --quiet python -m mriaka.build
scripts/tailwind.sh

# The address of the interface that leads to the network (a route lookup only: nothing is sent).
ip="$(ip -4 route get 1.1.1.1 | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}')"
echo "On the phone (same Wi-Fi): http://${ip:-<this computer>}:${port}/"
exec "$uv" run --quiet python -m http.server "$port" --bind 0.0.0.0 -d site
