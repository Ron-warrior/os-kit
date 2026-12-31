#!/usr/bin/env bash
# Self-test for os-kit that needs no QEMU: syntax checks and a release-sums round trip.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

python3 -m py_compile "$ROOT/bin/qemu-boot.py"
python3 "$ROOT/tests/test_qemu_boot.py"
bash -n "$ROOT/bin/release-sums.sh"
echo "syntax ok"

mkdir -p "$tmp/assets"
printf 'alpha\n' > "$tmp/assets/a.iso"
printf 'beta\n' > "$tmp/assets/b.iso"
"$ROOT/bin/release-sums.sh" write "$tmp/assets" a.iso b.iso >/dev/null
[ "$(wc -l < "$tmp/assets/SHA256SUMS")" -eq 2 ]
"$ROOT/bin/release-sums.sh" verify "$tmp/assets" >/dev/null
echo "verify ok"

# A changed file must fail the check.
printf 'tampered\n' >> "$tmp/assets/a.iso"
if "$ROOT/bin/release-sums.sh" verify "$tmp/assets" >/dev/null 2>&1; then
    echo "verify did not catch a changed file" >&2
    exit 1
fi
echo "tamper check ok"

# With no names, every file in the directory is summed, and SHA256SUMS never sums itself.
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

python3 "$ROOT/bin/qemu-boot.py" --help >/dev/null
echo "os-kit selftest passed"
