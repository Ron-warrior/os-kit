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

# ---- kit-upgrade.sh --------------------------------------------------------
sh -n "$ROOT/tools/kit-upgrade.sh"
[ -x "$ROOT/tools/kit-upgrade.sh" ] || { echo "tools/kit-upgrade.sh is not executable" >&2; exit 1; }
sh "$ROOT/tools/kit-upgrade.sh" --help | grep -q '^usage: tools/kit-upgrade.sh'

git init -q --bare "$tmp/kit-remote.git"
git init -q "$tmp/kit-work"
git -C "$tmp/kit-work" -c user.name=Test -c user.email=test@example.com commit -q --allow-empty -m one
git -C "$tmp/kit-work" tag v0.1.0
git -C "$tmp/kit-work" -c user.name=Test -c user.email=test@example.com commit -q --allow-empty -m two
git -C "$tmp/kit-work" -c user.name=Test -c user.email=test@example.com tag -a v0.2.0 -m v0.2.0
git -C "$tmp/kit-work" push -q "$tmp/kit-remote.git" \
    refs/tags/v0.1.0:refs/tags/v0.1.0 refs/tags/v0.2.0:refs/tags/v0.2.0

make_upgrade_app() {
    local dir=$1 heading=$2
    mkdir -p "$dir/scripts" "$dir/.github/workflows"
    cat > "$dir/scripts/os-kit.sh" <<'EOF'
#!/usr/bin/env bash
OS_KIT_REV="v0.1.0"
EOF
    cat > "$dir/scripts/kit-pin.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
expected="v0.1.0"
rev=$(sed -n 's/^OS_KIT_REV="\([^"]*\)"$/\1/p' "$root/scripts/os-kit.sh" | head -n 1)
[ -n "$rev" ] || rev=$expected
printf 'os-kit %s\n' "$rev"
EOF
    chmod +x "$dir/scripts/os-kit.sh" "$dir/scripts/kit-pin.sh"
    cat > "$dir/.github/workflows/kit-check.yml" <<'EOF'
name: Kit check
on: [push]
jobs:
  kit-check:
    uses: Ron-warrior/os-kit/.github/workflows/kit-check.yml@v0.1.0
    with:
      kit_ref: v0.1.0
      adopter_repo: Ron-warrior/Demo
EOF
    cat > "$dir/.github/workflows/release-sync.yml" <<'EOF'
name: Release sync guard
on: [workflow_dispatch]
jobs:
  guard:
    uses: Ron-warrior/os-kit/.github/workflows/release-sync.yml@v0.1.0
    with:
      mode: app
      repo: Ron-warrior/Demo
      kit_ref: v0.1.0
EOF
    cat > "$dir/README.md" <<EOF
# Demo App

$heading

This app pins os-kit at the \`v0.1.0\` tag.
EOF
}

snapshot_app() {
    find "$1" -type f -exec cksum {} + | sort
}

make_upgrade_app "$tmp/up-app" "## Kits"
snapshot_app "$tmp/up-app" > "$tmp/up-before"
if KIT_UPGRADE_REMOTE="$tmp/kit-remote.git" sh "$ROOT/tools/kit-upgrade.sh" \
    --check "$tmp/up-app" > "$tmp/up-check.out" 2> "$tmp/up-check.err"; then
    echo "kit-upgrade --check passed on a behind app" >&2
    exit 1
fi
grep -q '^behind: ' "$tmp/up-check.out"
snapshot_app "$tmp/up-app" > "$tmp/up-after"
cmp -s "$tmp/up-before" "$tmp/up-after" || { echo "kit-upgrade --check changed files" >&2; exit 1; }

if KIT_UPGRADE_REMOTE="$tmp/kit-remote.git" sh "$ROOT/tools/kit-upgrade.sh" \
    "$tmp/up-app" v9.9.9 > "$tmp/up-bad.out" 2> "$tmp/up-bad.err"; then
    echo "kit-upgrade accepted an unknown tag" >&2
    exit 1
fi
grep -q 'v9.9.9' "$tmp/up-bad.err"
grep -q 'v0.1.0' "$tmp/up-bad.err"
grep -q 'v0.2.0' "$tmp/up-bad.err"
snapshot_app "$tmp/up-app" > "$tmp/up-after"
cmp -s "$tmp/up-before" "$tmp/up-after" || { echo "unknown tag changed files" >&2; exit 1; }

up_out=$(KIT_UPGRADE_REMOTE="$tmp/kit-remote.git" sh "$ROOT/tools/kit-upgrade.sh" "$tmp/up-app")
printf '%s\n' "$up_out" | grep -q 'diff --git a/scripts/os-kit.sh b/scripts/os-kit.sh'
printf '%s\n' "$up_out" | grep -q '^+OS_KIT_REV="v0.2.0"$'
printf '%s\n' "$up_out" | grep -q 'diff --git a/.github/workflows/kit-check.yml b/.github/workflows/kit-check.yml'
printf '%s\n' "$up_out" | grep -q 'diff --git a/README.md b/README.md'
grep -qx 'OS_KIT_REV="v0.2.0"' "$tmp/up-app/scripts/os-kit.sh"
grep -q 'expected="v0.2.0"' "$tmp/up-app/scripts/kit-pin.sh"
grep -q 'kit-check.yml@v0.2.0' "$tmp/up-app/.github/workflows/kit-check.yml"
grep -q 'kit_ref: v0.2.0' "$tmp/up-app/.github/workflows/kit-check.yml"
grep -q 'release-sync.yml@v0.2.0' "$tmp/up-app/.github/workflows/release-sync.yml"
grep -q 'kit_ref: v0.2.0' "$tmp/up-app/.github/workflows/release-sync.yml"
grep -q 'pins os-kit at the `v0.2.0` tag' "$tmp/up-app/README.md"
[ "$(bash "$tmp/up-app/scripts/kit-pin.sh")" = "os-kit v0.2.0" ]
KIT_UPGRADE_REMOTE="$tmp/kit-remote.git" sh "$ROOT/tools/kit-upgrade.sh" --check "$tmp/up-app" \
    | grep -q '^ok: '

# Explicit target, halcora-like README heading, and a custom guard left alone.
make_upgrade_app "$tmp/up-app2" "### Shared tooling (os-kit)"
cat > "$tmp/up-app2/.github/workflows/release-sync.yml" <<'EOF'
name: Release sync guard
on: [workflow_dispatch]
jobs:
  guard:
    runs-on: ubuntu-latest
    steps:
      - run: echo "https://github.com/Ron-warrior/os-kit.git"
EOF
cp "$tmp/up-app2/.github/workflows/release-sync.yml" "$tmp/custom-release-sync.before"
KIT_UPGRADE_REMOTE="$tmp/kit-remote.git" sh "$ROOT/tools/kit-upgrade.sh" \
    "$tmp/up-app2" v0.2.0 > "$tmp/up2.out"
grep -q '^### Shared tooling (os-kit)$' "$tmp/up-app2/README.md"
grep -q 'pins os-kit at the `v0.2.0` tag' "$tmp/up-app2/README.md"
cmp -s "$tmp/custom-release-sync.before" "$tmp/up-app2/.github/workflows/release-sync.yml" || {
    echo "kit-upgrade changed a custom release-sync guard" >&2
    exit 1
}
echo "kit-upgrade ok"

# ---- kit-doctor.sh ---------------------------------------------------------
sh -n "$ROOT/tools/kit-doctor.sh"
[ -x "$ROOT/tools/kit-doctor.sh" ] || { echo "tools/kit-doctor.sh is not executable" >&2; exit 1; }
sh "$ROOT/tools/kit-doctor.sh" --help | grep -q '^usage: tools/kit-doctor.sh'

mkdir -p "$tmp/doctor-apps"
cp -a "$tmp/up-app" "$tmp/doctor-apps/app-a"
make_upgrade_app "$tmp/doctor-apps/app-b" "## Kits"
KIT_UPGRADE_REMOTE="$tmp/kit-remote.git" sh "$ROOT/tools/kit-upgrade.sh" \
    "$tmp/doctor-apps/app-b" >/dev/null
cat > "$tmp/doctor-apps/app-b/.github/workflows/release-sync.yml" <<'EOF'
name: Release sync guard
on: [workflow_dispatch]
jobs:
  guard:
    runs-on: ubuntu-latest
    steps:
      - name: Check release sync
        run: |
          set -euo pipefail
          [ -f scripts/os-kit.sh ]
          PIN="$(sed -n 's/^OS_KIT_REV="\([^"]*\)"$/\1/p' scripts/os-kit.sh | head -n 1)"
          [ -n "$PIN" ]
EOF
mkdir -p "$tmp/doctor-apps/not-an-app"
printf 'skip me\n' > "$tmp/doctor-apps/not-an-app/README.md"

doctor_out=$(KIT_DOCTOR_REMOTE="$tmp/kit-remote.git" \
    sh "$ROOT/tools/kit-doctor.sh" "$tmp/doctor-apps")
printf '%s\n' "$doctor_out" | grep -q 'APP'
printf '%s\n' "$doctor_out" | grep -Eq '^app-a[[:space:]]+v0\.2\.0[[:space:]]+v0\.2\.0[[:space:]]+current[[:space:]]+yes$'
printf '%s\n' "$doctor_out" | grep -Eq '^app-b[[:space:]]+v0\.2\.0[[:space:]]+v0\.2\.0[[:space:]]+current[[:space:]]+yes$'
if printf '%s\n' "$doctor_out" | grep -q 'not-an-app'; then
    echo "kit-doctor included a non-app folder" >&2
    exit 1
fi
KIT_UPGRADE_REMOTE="$tmp/kit-remote.git" \
    sh "$ROOT/tools/kit-doctor.sh" --check "$tmp/doctor-apps" >/dev/null

# A behind app is flagged and --check exits non-zero.
make_upgrade_app "$tmp/doctor-apps/app-c" "## Kits"
doctor_behind=$(KIT_DOCTOR_REMOTE="$tmp/kit-remote.git" \
    sh "$ROOT/tools/kit-doctor.sh" "$tmp/doctor-apps")
printf '%s\n' "$doctor_behind" | grep -Eq '^app-c[[:space:]]+v0\.1\.0[[:space:]]+v0\.2\.0[[:space:]]+behind[[:space:]]+yes$'
if KIT_DOCTOR_REMOTE="$tmp/kit-remote.git" \
    sh "$ROOT/tools/kit-doctor.sh" --check "$tmp/doctor-apps" >/dev/null; then
    echo "kit-doctor --check passed with a behind app" >&2
    exit 1
fi

# Revert the behind app; every app is current again.
rm -rf "$tmp/doctor-apps/app-c"
KIT_DOCTOR_REMOTE="$tmp/kit-remote.git" \
    sh "$ROOT/tools/kit-doctor.sh" --check "$tmp/doctor-apps" >/dev/null

# Disagreement between the pin script and a caller is flagged.
mkdir -p "$tmp/doctor-bad"
cp -a "$tmp/doctor-apps/app-a" "$tmp/doctor-bad/doctor-disagree"
sed -i 's/kit_ref: v0\.2\.0/kit_ref: v0.1.0/' "$tmp/doctor-bad/doctor-disagree/.github/workflows/kit-check.yml"
doctor_bad=$(KIT_DOCTOR_REMOTE="$tmp/kit-remote.git" \
    sh "$ROOT/tools/kit-doctor.sh" "$tmp/doctor-bad")
printf '%s\n' "$doctor_bad" | grep -Eq '^doctor-disagree[[:space:]]+v0\.2\.0[[:space:]]+v0\.2\.0[[:space:]]+current[[:space:]]+no$'
if KIT_DOCTOR_REMOTE="$tmp/kit-remote.git" \
    sh "$ROOT/tools/kit-doctor.sh" --check "$tmp/doctor-bad" >/dev/null; then
    echo "kit-doctor --check passed with disagreeing callers" >&2
    exit 1
fi
echo "kit-doctor ok"

# ---- image-shrink.sh -------------------------------------------------------
tool="$ROOT/bin/image-shrink.sh"
[ -x "$tool" ] || { echo "bin/image-shrink.sh is not executable" >&2; exit 1; }
sh -n "$tool"
sh "$tool" --help | grep -q '^usage: image-shrink.sh'

command -v mke2fs >/dev/null 2>&1 || { echo "mke2fs not found; cannot test image-shrink" >&2; exit 1; }
shrink="$tmp/shrink"
mkdir -p "$shrink/payload"
printf 'halcora payload\n' > "$shrink/payload/hello.txt"
truncate -s 8M "$shrink/original.img"
mke2fs -q -t ext4 -F -d "$shrink/payload" "$shrink/original.img"
orig_sha=$(sha256sum "$shrink/original.img" | awk '{print $1}')
orig_size=$(stat -c %s "$shrink/original.img")

# Refuse to write over the input, and refuse to replace an existing output.
if sh "$tool" "$shrink/original.img" "$shrink/original.img" > "$shrink/same.out" 2>&1; then
    echo "image-shrink accepted output equal to input" >&2
    exit 1
fi
grep -q 'refusing to overwrite the original' "$shrink/same.out"
[ "$(sha256sum "$shrink/original.img" | awk '{print $1}')" = "$orig_sha" ] || {
    echo "image-shrink changed the input on refusal" >&2
    exit 1
}
printf 'keep me\n' > "$shrink/existing.img"
if sh "$tool" "$shrink/original.img" "$shrink/existing.img" >/dev/null 2>&1; then
    echo "image-shrink overwrote an existing output" >&2
    exit 1
fi
[ "$(cat "$shrink/existing.img")" = "keep me" ] || {
    echo "image-shrink changed an existing output" >&2
    exit 1
}

# Shrink a raw ext4 copy: report space, resize the copy, verify, keep original.
if ! sh "$tool" "$shrink/original.img" "$shrink/shrunk.img" > "$shrink/shrink.out" 2>&1; then
    cat "$shrink/shrink.out" >&2
    echo "image-shrink failed on a throwaway ext4 image" >&2
    exit 1
fi
grep -q '^used: [0-9][0-9]* bytes$' "$shrink/shrink.out"
grep -q '^free: [0-9][0-9]* bytes$' "$shrink/shrink.out"
grep -q '^verify: e2fsck -fn ok' "$shrink/shrink.out"
grep -q '^result: ok$' "$shrink/shrink.out"
[ "$(sha256sum "$shrink/original.img" | awk '{print $1}')" = "$orig_sha" ] || {
    echo "image-shrink changed the original image" >&2
    exit 1
}
[ -f "$shrink/shrunk.img" ] || { echo "image-shrink did not write the output" >&2; exit 1; }
[ "$(stat -c %s "$shrink/shrunk.img")" -lt "$orig_size" ] || {
    echo "image-shrink did not shrink the ext4 copy" >&2
    exit 1
}
e2fsck -fn "$shrink/shrunk.img" >/dev/null 2>&1 || {
    echo "image-shrink output failed e2fsck -fn" >&2
    exit 1
}
echo "image-shrink ext4 ok"

# ISO: fallback trims trailing padding on a non-hybrid copy without xorriso.
python3 "$ROOT/tests/make_test_iso.py" "$shrink/base.iso" >/dev/null
cp "$shrink/base.iso" "$shrink/padded.iso"
truncate -s +65536 "$shrink/padded.iso"
padded_sha=$(sha256sum "$shrink/padded.iso" | awk '{print $1}')
minbin="$shrink/minbin"
mkdir -p "$minbin"
for cmd in dirname basename pwd mktemp dd od tr sha256sum awk python3 cp stat truncate rm chmod mv cat readlink; do
    p=$(command -v "$cmd" 2>/dev/null || true)
    if [ -n "$p" ]; then ln -s "$p" "$minbin/$cmd"; fi
done
if ! PATH="$minbin" /bin/sh "$tool" "$shrink/padded.iso" "$shrink/trimmed.iso" > "$shrink/trim.out" 2>&1; then
    cat "$shrink/trim.out" >&2
    echo "image-shrink failed on an ISO copy" >&2
    exit 1
fi
grep -q '^shrink: trimmed trailing padding on copy' "$shrink/trim.out"
grep -q '^result: ok$' "$shrink/trim.out"
[ "$(sha256sum "$shrink/padded.iso" | awk '{print $1}')" = "$padded_sha" ] || {
    echo "image-shrink changed the original ISO" >&2
    exit 1
}
[ "$(stat -c %s "$shrink/trimmed.iso")" -lt "$(stat -c %s "$shrink/padded.iso")" ] || {
    echo "image-shrink did not trim ISO padding" >&2
    exit 1
}
python3 "$ROOT/bin/iso-check.py" "$shrink/trimmed.iso" --require-boot >/dev/null || {
    echo "image-shrink ISO output failed iso-check.py" >&2
    exit 1
}
echo "image-shrink iso trim ok"

# ISO: when xorriso is on PATH, the tool uses it on the copy.
fakebin="$shrink/fakebin"
mkdir -p "$fakebin"
cat > "$fakebin/xorriso" <<'EOF'
#!/bin/sh
in=""
out=""
while [ $# -gt 0 ]; do
    case "$1" in
        -indev) in=$2; shift 2 ;;
        -outdev) out=$2; shift 2 ;;
        *) shift ;;
    esac
done
cp -- "$in" "$out"
EOF
chmod +x "$fakebin/xorriso"
if ! PATH="$fakebin:$PATH" sh "$tool" "$shrink/base.iso" "$shrink/xorriso.iso" > "$shrink/xorriso.out" 2>&1; then
    cat "$shrink/xorriso.out" >&2
    echo "image-shrink failed with xorriso on PATH" >&2
    exit 1
fi
grep -q '^shrink: rebuilding compact ISO copy with xorriso$' "$shrink/xorriso.out"
grep -q '^result: ok$' "$shrink/xorriso.out"
python3 "$ROOT/bin/iso-check.py" "$shrink/xorriso.iso" --require-boot >/dev/null || {
    echo "image-shrink xorriso output failed iso-check.py" >&2
    exit 1
}
echo "image-shrink iso xorriso ok"

# qcow2 check runs when qemu-img is installed (skipped on hosts without it).
if command -v qemu-img >/dev/null 2>&1; then
    dd if=/dev/zero of="$shrink/qcow.raw" bs=1M count=4 status=none
    qemu-img convert -f raw -O qcow2 "$shrink/qcow.raw" "$shrink/qcow.qcow2"
    qcow_sha=$(sha256sum "$shrink/qcow.qcow2" | awk '{print $1}')
    if ! sh "$tool" "$shrink/qcow.qcow2" "$shrink/qcow.shrunk.qcow2" > "$shrink/qcow.out" 2>&1; then
        cat "$shrink/qcow.out" >&2
        echo "image-shrink failed on a qcow2 copy" >&2
        exit 1
    fi
    grep -q '^result: ok$' "$shrink/qcow.out"
    qemu-img check "$shrink/qcow.shrunk.qcow2" >/dev/null
    [ "$(sha256sum "$shrink/qcow.qcow2" | awk '{print $1}')" = "$qcow_sha" ] || {
        echo "image-shrink changed the original qcow2" >&2
        exit 1
    }
    echo "image-shrink qcow2 ok"
fi


# kit-check must strip the ^{} suffix from peeled annotated tags.
if ! grep -Fq 'name="${name%'"'"'^{}'"'"'}"' "$ROOT/.github/workflows/kit-check.yml"; then
    echo "kit-check.yml does not strip the ^{} suffix from peeled tags" >&2
    exit 1
fi
peeled='v9.9.9^{}'
if [ "${peeled%'"'"'^{}'"'"'}" != 'v9.9.9' ]; then
    echo "peeled tag parsing test failed" >&2
    exit 1
fi
echo "peeled tag parsing ok"

echo "os-kit selftest passed"
