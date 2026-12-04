#!/usr/bin/env bash
# Build src/mriaka/static/vendor/echarts.min.js: a custom ECharts build with only the parts the site uses.
#
# The full echarts.min.js holds every chart type and component; the site needs line and bar charts with a few
# components (scripts/echarts_entry.js lists them). esbuild keeps only what the entry imports, so the phone
# downloads less. The output is committed, so the pipeline does not run this script; run it again only when the
# versions or the list of parts change.
#
# No npm: the npm registry tarballs are downloaded with curl, each pinned to one version and checked against its
# dist.integrity (sha512, from https://registry.npmjs.org/<package>/<version>), so a changed download fails the
# build instead of running unknown code. They are kept in .cache/tools/ and downloaded again only when a version
# changes.
#
# Usage, from the repository root:  scripts/build_echarts.sh            (Linux x64: esbuild is a native binary)
set -euo pipefail

echarts_version="6.1.0"
zrender_version="6.1.0"  # the exact version echarts 6.1.0 depends on
tslib_version="2.3.0"    # the exact version echarts and zrender depend on
esbuild_version="0.28.2"

# name version tarball-url sha512 (base64, as in dist.integrity)
packages=(
    "echarts ${echarts_version} https://registry.npmjs.org/echarts/-/echarts-${echarts_version}.tgz q0yaFPggC9FUdsWH4blavRWFmxdrIodbkoKNAjJudAI6CA9gNPxHtV2RcZNEepZVlk4yvBYkOkbk6HIVpIyHZA=="
    "zrender ${zrender_version} https://registry.npmjs.org/zrender/-/zrender-${zrender_version}.tgz oEGMDB6pOP2S6OwRR4PdVv610zrjnA3Bh+JnSG12fYJlBKjtNAoEb5fSUoCOOINlH96I2fU38/A2UpRKs67xYQ=="
    "tslib ${tslib_version} https://registry.npmjs.org/tslib/-/tslib-${tslib_version}.tgz N82ooyxVNm6h1riLCoyS9e3fuJ3AMG2zIZs2Gd1ATcSFjSA23Q0fzjjZeh0jbJvWVDZ0cJT8yaNNaaXHzueNjg=="
    "esbuild ${esbuild_version} https://registry.npmjs.org/@esbuild/linux-x64/-/linux-x64-${esbuild_version}.tgz 4xTZr1FUmSoQW4XIWmit3tzQrUTZM+N3P0XV8xROKYF50XfI7xeO90+1bZvNwxIufQ9hDQVRJH5YhgPVF8A/HQ=="
)

entry="scripts/echarts_entry.js"
vendor="src/mriaka/static/vendor"
output="${vendor}/echarts.min.js"
# One folder per set of versions: esbuild resolves "echarts/core" from its node_modules/.
work=".cache/tools/echarts-${echarts_version}-zrender-${zrender_version}-esbuild-${esbuild_version}"

fetch() {  # name version url sha512 -> unpacked into $work/node_modules/<name>/
    local name="$1" version="$2" url="$3" sha512="$4"
    local target="${work}/node_modules/${name}"
    [ -f "${target}/package.json" ] && return
    local tarball="${work}/${name}-${version}.tgz"
    mkdir -p "$work"
    echo "echarts: downloading ${name} ${version}" >&2
    curl --fail --silent --show-error --location --retry 3 --output "${tarball}.tmp" "$url"
    local actual
    actual="$(openssl dgst -sha512 -binary "${tarball}.tmp" | base64 -w0)"
    if [ "$actual" != "$sha512" ]; then
        echo "echarts: ${name} ${version}: sha512 mismatch (got ${actual})" >&2
        rm -f "${tarball}.tmp"
        exit 1
    fi
    mv "${tarball}.tmp" "$tarball"
    rm -rf "$target"
    mkdir -p "$target"
    # npm tarballs hold one folder, "package/".
    tar --extract --gzip --file "$tarball" --directory "$target" --strip-components=1 --no-same-owner
}

for line in "${packages[@]}"; do
    # shellcheck disable=SC2086  # the fields are split on purpose
    fetch $line
done

header="/*! ECharts ${echarts_version} custom build (zrender ${zrender_version}, tslib ${tslib_version}), built by scripts/build_echarts.sh with esbuild ${esbuild_version}.
 * Parts: core, LineChart, BarChart, GridComponent, TooltipComponent, DataZoomInsideComponent, MarkLineComponent,
 * MarkAreaComponent, LegendComponent, CanvasRenderer.
 * Licences: ECharts Apache-2.0 (LICENSE-echarts, NOTICE-echarts; its util/number embeds d3 code, BSD-3-Clause,
 * LICENSE-d3), zrender BSD-3-Clause (LICENSE-zrender), tslib 0BSD (LICENSE-tslib). */"

mkdir -p "$vendor"
# NODE_PATH: esbuild finds "echarts/core" (and echarts finds zrender and tslib) in the downloaded packages.
NODE_PATH="${work}/node_modules" "${work}/node_modules/esbuild/bin/esbuild" "$entry" \
    --bundle --minify --format=iife --global-name=echarts --target=es2020 \
    --legal-comments=none --log-level=warning \
    --banner:js="$header" \
    --outfile="${output}.tmp"
mv "${output}.tmp" "$output"

# The licences travel with the code (Apache-2.0 section 4: a copy of the licence and the NOTICE file;
# BSD-3-Clause: the copyright notice in binary forms). ECharts' LICENSE lists d3 code in src/util/number.ts,
# which every build includes.
cp "${work}/node_modules/echarts/LICENSE" "${vendor}/LICENSE-echarts"
cp "${work}/node_modules/echarts/NOTICE" "${vendor}/NOTICE-echarts"
cp "${work}/node_modules/echarts/licenses/LICENSE-d3" "${vendor}/LICENSE-d3"
cp "${work}/node_modules/zrender/LICENSE" "${vendor}/LICENSE-zrender"
cp "${work}/node_modules/tslib/LICENSE.txt" "${vendor}/LICENSE-tslib"

echo "echarts: wrote ${output} ($(wc -c <"$output") bytes, $(gzip -9 -c "$output" | wc -c) gzip)" >&2
