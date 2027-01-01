#!/usr/bin/env bash
# Check every release asset in a folder before or after upload:
#   1. <dir>/SHA256SUMS verifies with release-sums.sh;
#   2. every *.iso in <dir> is listed in SHA256SUMS;
#   3. every *.iso passes iso-check.py.
#
#   release-check.sh <dir> [--require-boot] [--expect-label NAME]
#
# --require-boot and --expect-label apply to each ISO. Exit code 1 on any failure.
set -euo pipefail

usage() {
    echo "usage: release-check.sh <dir> [--require-boot] [--expect-label NAME]" >&2
    exit 2
}

[ $# -ge 1 ] || usage
dir=$1
shift
require_boot=0
label=""
while [ $# -gt 0 ]; do
    case "$1" in
        --require-boot) require_boot=1; shift ;;
        --expect-label) label=${2:?}; shift 2 ;;
        -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
        *) echo "unknown arg: $1" >&2; usage ;;
    esac
done

[ -d "$dir" ] || { echo "not a directory: $dir" >&2; exit 1; }
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dir=$(cd "$dir" && pwd)
sums=$dir/SHA256SUMS
[ -f "$sums" ] || { echo "no SHA256SUMS in $dir" >&2; exit 1; }

bash "$HERE/release-sums.sh" verify "$dir"

isos=()
while IFS= read -r -d '' f; do
    isos+=("$f")
done < <(find "$dir" -maxdepth 1 -type f -name '*.iso' -printf '%f\0' | LC_ALL=C sort -z)

if [ ${#isos[@]} -eq 0 ]; then
    echo "no ISO files in $dir; checksums ok"
    exit 0
fi

status=0
for iso in "${isos[@]}"; do
    if ! grep -Fq "  $iso" "$sums"; then
        echo "ISO not listed in SHA256SUMS: $iso" >&2
        status=1
    fi
    args=()
    if [ "$require_boot" -eq 1 ]; then args+=(--require-boot); fi
    if [ -n "$label" ]; then args+=(--expect-label "$label"); fi
    if ! python3 "$HERE/iso-check.py" "$dir/$iso" "${args[@]}"; then
        status=1
    fi
done
exit "$status"
