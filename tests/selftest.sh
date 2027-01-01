#!/usr/bin/env bash
# Self-test for os-kit that needs no QEMU: syntax, unit tests, ISO checks and
# a release sums/check round trip.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

python3 -m py_compile "$ROOT/bin/qemu-boot.py" "$ROOT/bin/iso-check.py" "$ROOT/bin/qemu-install.py"
python3 "$ROOT/tests/test_qemu_boot.py" >/dev/null
python3 "$ROOT/tests/test_qemu_install.py" >/dev/null
python3 "$ROOT/tests/test_iso_check.py" >/dev/null
for f in "$ROOT"/bin/*.sh "$ROOT"/tests/*.sh; do bash -n "$f"; done
echo "syntax and unit tests ok"

# release-sums round trip
mkdir -p "$tmp/assets"
printf 'alpha\n' > "$tmp/assets/a.bin"
printf 'beta\n' > "$tmp/assets/b.bin"
"$ROOT/bin/release-sums.sh" write "$tmp/assets" a.bin b.bin >/dev/null
[ "$(wc -l < "$tmp/assets/SHA256SUMS")" -eq 2 ]
"$ROOT/bin/release-sums.sh" verify "$tmp/assets" >/dev/null
echo "verify ok"

# A changed file must fail the check.
printf 'tampered\n' >> "$tmp/assets/a.bin"
if "$ROOT/bin/release-sums.sh" verify "$tmp/assets" >/dev/null 2>&1; then
    echo "verify did not catch a changed file" >&2
    exit 1
fi
echo "tamper check ok"

# With no names, every top-level file is summed, and SHA256SUMS never sums itself.
mkdir -p "$tmp/all"
printf 'one\n' > "$tmp/all/one.bin"
printf 'two\n' > "$tmp/all/two.bin"
"$ROOT/bin/release-sums.sh" write "$tmp/all" >/dev/null
[ "$(wc -l < "$tmp/all/SHA256SUMS")" -eq 2 ]
grep -q ' one.bin$' "$tmp/all/SHA256SUMS"
grep -q ' two.bin$' "$tmp/all/SHA256SUMS"
"$ROOT/bin/release-sums.sh" write "$tmp/all" >/dev/null
[ "$(wc -l < "$tmp/all/SHA256SUMS")" -eq 2 ]
"$ROOT/bin/release-sums.sh" verify "$tmp/all" >/dev/null

# A missing file fails the write and leaves the previous SHA256SUMS intact.
if "$ROOT/bin/release-sums.sh" write "$tmp/all" nope.bin >/dev/null 2>&1; then
    echo "write did not fail on a missing file" >&2
    exit 1
fi
"$ROOT/bin/release-sums.sh" verify "$tmp/all" >/dev/null
echo "default file list ok"

# Release check: synthetic bootable ISO + SHA256SUMS must pass all checks.
mkdir -p "$tmp/release"
python3 "$ROOT/tests/make_test_iso.py" "$tmp/release/oskit-test.iso" >/dev/null
printf 'notes\n' > "$tmp/release/notes.txt"
"$ROOT/bin/release-sums.sh" write "$tmp/release" >/dev/null
"$ROOT/bin/release-check.sh" "$tmp/release" --require-boot --expect-label OSKIT_TEST >/dev/null
echo "release check ok"

# It must fail on a wrong label, a missing checksum entry, or a tampered ISO.
if "$ROOT/bin/release-check.sh" "$tmp/release" --expect-label WRONG >/dev/null 2>&1; then
    echo "release-check did not catch a wrong label" >&2
    exit 1
fi
python3 "$ROOT/tests/make_test_iso.py" "$tmp/release/extra.iso" >/dev/null
if "$ROOT/bin/release-check.sh" "$tmp/release" >/dev/null 2>&1; then
    echo "release-check did not catch an unlisted ISO" >&2
    exit 1
fi
rm -f "$tmp/release/extra.iso"
printf 'x' >> "$tmp/release/oskit-test.iso"
if "$ROOT/bin/release-check.sh" "$tmp/release" >/dev/null 2>&1; then
    echo "release-check did not catch a tampered ISO" >&2
    exit 1
fi
echo "release check failures ok"

# Dry-run paths of qemu-boot.py (no QEMU needed).
python3 "$ROOT/bin/qemu-boot.py" --iso "$tmp/release/oskit-test.iso" --dry-run --mem 256 >/dev/null
python3 "$ROOT/tests/make_test_boot.py" "$tmp/test.img" >/dev/null
python3 "$ROOT/bin/qemu-boot.py" --disk "$tmp/test.img" --dry-run >/dev/null
out=$(python3 "$ROOT/bin/qemu-boot.py" --iso "$tmp/release/oskit-test.iso" --dry-run --no-kvm --mem 256 --expect X --serial "$tmp/s.log")
case "$out" in *"-cdrom"*"-serial"*) ;; *) echo "dry-run output missing flags" >&2; exit 1 ;; esac
python3 "$ROOT/bin/qemu-boot.py" --help >/dev/null
python3 "$ROOT/bin/iso-check.py" --help >/dev/null
echo "dry-run ok"

echo "os-kit selftest passed"
