#!/usr/bin/env bash
# Build site/static/app.css with the Tailwind CSS standalone CLI (one binary, no npm).
#
# The binary is pinned to one version and checked against its SHA-256 from the release's sha256sums.txt, so a
# changed or broken download fails the build instead of running unknown code. It is kept in .cache/tools/ and
# downloaded again only when the version changes.
#
# Usage, from the repository root:  scripts/tailwind.sh            (Linux x64: the laptop and GitHub Actions)
set -euo pipefail

version="v4.3.5"
sha256="e47695cee3f0d90623a91f3939b08bdee610eb5ad99340adff9d4145b284d6cc"  # tailwindcss-linux-x64, sha256sums.txt
url="https://github.com/tailwindlabs/tailwindcss/releases/download/${version}/tailwindcss-linux-x64"

input="src/mriaka/styles/app.css"
output="${SITE_ROOT:-site}/static/app.css"
tool=".cache/tools/tailwindcss-${version}"

if [ ! -x "$tool" ]; then
    mkdir -p "$(dirname "$tool")"
    echo "tailwind: downloading ${version}" >&2
    curl --fail --silent --show-error --location --retry 3 --output "${tool}.tmp" "$url"
    echo "${sha256}  ${tool}.tmp" | sha256sum --check --quiet
    chmod +x "${tool}.tmp"
    mv "${tool}.tmp" "$tool"
fi

mkdir -p "$(dirname "$output")"
"$tool" --input "$input" --output "$output" --minify
