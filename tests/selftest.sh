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

python3 "$ROOT/bin/qemu-boot.py" --help >/dev/null
echo "os-kit selftest passed"
