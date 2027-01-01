#!/usr/bin/env bash
# Real QEMU boot proof for qemu-boot.py: boot a tiny generated El Torito ISO
# and a raw boot-sector disk, check the serial marker and PNG screenshots.
#
#   tests/qemu_proof.sh [--qemu PATH] [--out DIR]
#
# Needs qemu-system-x86_64 (PATH, --qemu, or $QEMU_BIN). Without QEMU the
# script prints SKIP and exits 0 so it is safe in a plain unit-test run.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
QEMU_BIN=${QEMU_BIN:-}
OUT=""
while [ $# -gt 0 ]; do
    case "$1" in
        --qemu) QEMU_BIN=${2:?}; shift 2 ;;
        --out) OUT=${2:?}; shift 2 ;;
        -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
        *) echo "unknown arg: $1" >&2; exit 2 ;;
    esac
done
if [ -z "$QEMU_BIN" ]; then
    QEMU_BIN=$(command -v qemu-system-x86_64 || true)
fi
if [ -z "$QEMU_BIN" ] || { [ ! -x "$QEMU_BIN" ] && ! command -v "$QEMU_BIN" >/dev/null 2>&1; }; then
    echo "SKIP: qemu-system-x86_64 not found (set QEMU_BIN or --qemu)"
    exit 0
fi

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
python3 "$ROOT/tests/make_test_iso.py" "$tmp/test.iso" >/dev/null
printf 'note proof run\nwait 1\nhmp info status\n' > "$tmp/steps.txt"

echo "== ISO boot (El Torito, BIOS, TCG) =="
python3 "$ROOT/bin/qemu-boot.py" --qemu "$QEMU_BIN" --iso "$tmp/test.iso" \
    --mem 256 --no-kvm --seconds 30 --serial "$tmp/iso-serial.log" \
    --shot "$tmp/iso-shot.png" --actions "$tmp/steps.txt" \
    --expect OSKIT_QEMU_BOOT_OK --expect-early
grep -q OSKIT_QEMU_BOOT_OK "$tmp/iso-serial.log"
python3 - "$tmp/iso-shot.png" <<'PY'
import sys
p = sys.argv[1]
data = open(p, "rb").read()
assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
assert len(data) > 500, "PNG is too small"
print("iso screenshot ok: %d bytes PNG" % len(data))
PY

echo "== raw disk boot (BIOS boot sector, IDE, TCG) =="
python3 "$ROOT/tests/make_test_boot.py" "$tmp/test.img" >/dev/null
python3 "$ROOT/bin/qemu-boot.py" --qemu "$QEMU_BIN" --disk "$tmp/test.img" --disk-if ide \
    --mem 256 --no-kvm --seconds 30 --serial "$tmp/disk-serial.log" \
    --shot "$tmp/disk-shot.png" --expect OSKIT_QEMU_BOOT_OK --expect-early
grep -q OSKIT_QEMU_BOOT_OK "$tmp/disk-serial.log"
python3 - "$tmp/disk-shot.png" <<'PY'
import sys
data = open(sys.argv[1], "rb").read()
assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
assert len(data) > 500, "PNG is too small"
print("disk screenshot ok: %d bytes PNG" % len(data))
PY

if [ -n "$OUT" ]; then
    mkdir -p "$OUT"
    cp "$tmp/iso-serial.log" "$tmp/iso-shot.png" "$tmp/disk-serial.log" "$tmp/disk-shot.png" "$OUT/"
    echo "proof artifacts copied to $OUT"
fi
echo "QEMU proof passed: real ISO and disk boots, serial marker and PNG shots"
