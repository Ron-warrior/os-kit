#!/usr/bin/env bash
# Write or check the SHA256SUMS file for release assets.
#
#   release-sums.sh write <dir> [files...]   write <dir>/SHA256SUMS for the named files, or all files in <dir>
#   release-sums.sh verify <dir>             check <dir>/SHA256SUMS against the files
#
# File names are stored without a directory prefix, the same way the release
# assets are downloaded. One file, one line: "<sha256>  <name>".
set -euo pipefail

usage() {
    echo "usage: release-sums.sh write|verify <dir> [files...]" >&2
    exit 2
}

[ $# -ge 2 ] || usage
mode=$1
dir=$2
shift 2

[ -d "$dir" ] || { echo "not a directory: $dir" >&2; exit 1; }
dir=$(cd "$dir" && pwd)
sums=$dir/SHA256SUMS

case "$mode" in
    write)
        cd "$dir"
        if [ $# -eq 0 ]; then
            mapfile -t files < <(find . -maxdepth 1 -type f ! -name SHA256SUMS -printf '%f\n' | LC_ALL=C sort)
        else
            files=("$@")
        fi
        [ ${#files[@]} -gt 0 ] || { echo "no files to sum in $dir" >&2; exit 1; }
        : > "$sums.tmp"
        for f in "${files[@]}"; do
            [ -f "$f" ] || { echo "missing file: $f" >&2; rm -f "$sums.tmp"; exit 1; }
            sha256sum -- "$f" >> "$sums.tmp"
        done
        mv "$sums.tmp" "$sums"
        echo "wrote $sums (${#files[@]} files)"
        cat "$sums"
        ;;
    verify)
        cd "$dir"
        [ -f "$sums" ] || { echo "no SHA256SUMS in $dir" >&2; exit 1; }
        sha256sum --check --strict "$sums"
        ;;
    *)
        usage
        ;;
esac
