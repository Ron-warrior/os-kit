#!/bin/sh
# Shrink an ISO or disk image copy and verify the result without booting it.
# The original image is never modified: every destructive step runs on a
# temporary copy next to <output>, and the copy is renamed into place only
# after it passes verification. An output path equal to the input is refused.
set -eu

usage() {
    cat <<'EOF'
usage: image-shrink.sh [--kind auto|iso|disk|qcow2] <input> <output>

Report used and free space, shrink a copy, verify the copy, and keep the
original image unchanged. Nothing is mounted or booted.

  --kind auto     Detect ISO 9660, qcow2 or raw ext disk (default)
  --kind iso      ISO 9660 image; uses xorriso when installed, otherwise trims
                  trailing padding on a non-hybrid ISO copy
  --kind disk     Raw ext2/3/4 disk image; uses e2fsck and resize2fs -M
  --kind qcow2    qcow2 disk image; uses qemu-img convert -c and qemu-img check
  --help          Show this help

Safety: <output> must differ from <input> and must not exist. Every
destructive command runs on a temporary copy in the output directory; the
original SHA-256 is checked before and after. Success exits 0, a failed check
or shrink exits 1, and a usage error exits 2.
EOF
}

die() {
    echo "image-shrink: $*" >&2
    exit 1
}

have() {
    command -v "$1" >/dev/null 2>&1
}

HERE=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

workdir=""
cleanup() {
    if [ -n "${workdir:-}" ]; then
        rm -rf -- "$workdir"
    fi
}
trap cleanup 0
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM
trap 'cleanup; exit 129' HUP

kind=auto
while [ $# -gt 0 ]; do
    case "$1" in
        --help|-h)
            usage
            exit 0
            ;;
        --kind)
            [ $# -ge 2 ] || die "--kind needs a value"
            kind=$2
            shift 2
            ;;
        --kind=*)
            kind=${1#--kind=}
            shift
            ;;
        --)
            shift
            break
            ;;
        -*)
            echo "image-shrink: unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
        *)
            break
            ;;
    esac
done

[ $# -eq 2 ] || {
    usage >&2
    exit 2
}

in=$1
out=$2
case "$kind" in
    auto|iso|disk|qcow2) ;;
    *)
        die "unknown kind: $kind (use auto, iso, disk or qcow2)"
        ;;
esac

[ -e "$in" ] || die "input not found: $in"
[ -f "$in" ] || die "input is not a regular file: $in"
[ -r "$in" ] || die "input is not readable: $in"

in_dir=$(CDPATH= cd -- "$(dirname -- "$in")" && pwd) || die "cannot resolve input directory"
in_abs="$in_dir/$(basename -- "$in")"
out_parent=$(dirname -- "$out")
[ -d "$out_parent" ] || die "output directory not found: $out_parent"
out_dir=$(CDPATH= cd -- "$out_parent" && pwd) || die "cannot resolve output directory"
out_abs="$out_dir/$(basename -- "$out")"

[ "$in_abs" != "$out_abs" ] ||
    die "output equals input; refusing to overwrite the original"
if [ -e "$out_abs" ] || [ -L "$out_abs" ]; then
    die "output already exists: $out (refusing to overwrite)"
fi
if have readlink; then
    in_real=$(readlink -f -- "$in_abs" 2>/dev/null || printf '%s' "$in_abs")
    out_real=$(readlink -f -- "$out_abs" 2>/dev/null || printf '%s' "$out_abs")
    [ "$in_real" != "$out_real" ] ||
        die "output resolves to input; refusing to overwrite the original"
fi

orig_sha=$(sha256sum -- "$in_abs" | awk '{print $1}')
orig_size=$(stat -c %s -- "$in_abs")

if [ "$kind" = auto ]; then
    sig=$(od -An -tx1 -N 4 "$in_abs" | tr -d ' \n')
    if [ "$sig" = "514649fb" ]; then
        kind=qcow2
    else
        iso_magic=$(dd if="$in_abs" bs=2048 skip=16 count=1 2>/dev/null |
            dd bs=1 skip=1 count=5 2>/dev/null || true)
        if [ "$iso_magic" = "CD001" ]; then
            kind=iso
        elif have dumpe2fs && dumpe2fs -h "$in_abs" >/dev/null 2>&1; then
            kind=disk
        else
            die "cannot detect image type; use --kind iso, --kind disk or --kind qcow2"
        fi
    fi
fi

iso_fields() {
    python3 "$HERE/iso-check.py" "$1" --json | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(1)
boot = sum(1 for e in d.get("boot_entries", []) if e.get("bootable"))
print(d["size"], d["volume_blocks"], d["block_size"],
      1 if d.get("hybrid_mbr") else 0,
      1 if d.get("hybrid_gpt") else 0, boot)
'
}

ext_fields() {
    dumpe2fs -h "$1" 2>/dev/null | awk '
        /^Block count:/ { bc = $3 }
        /^Free blocks:/ { fb = $3 }
        /^Block size:/ { bs = $3 }
        END {
            if (bc == "" || fb == "" || bs == "") exit 1
            print bc, fb, bs
        }
    '
}

qcow_fields() {
    qemu-img info --output=json "$1" 2>/dev/null | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(1)
print(int(d["virtual-size"]), int(d.get("actual-size", 0)))
'
}

case "$kind" in
    iso)
        have python3 || die "python3 is required for ISO images"
        vals=$(iso_fields "$in_abs") || die "invalid ISO 9660 image: $in"
        set -- $vals
        in_size=$1
        in_blocks=$2
        in_bs=$3
        in_mbr=$4
        in_gpt=$5
        in_boot=$6
        in_used=$((in_blocks * in_bs))
        in_free=$((in_size - in_used))
        [ "$in_free" -ge 0 ] || in_free=0
        in_kind="iso9660"
        ;;
    disk)
        have dumpe2fs || die "dumpe2fs (e2fsprogs) is required for disk images"
        vals=$(ext_fields "$in_abs") || die "not a raw ext2/3/4 disk image: $in"
        set -- $vals
        in_blocks=$1
        in_free_blocks=$2
        in_bs=$3
        in_size=$(stat -c %s -- "$in_abs")
        in_used=$(((in_blocks - in_free_blocks) * in_bs))
        in_free=$((in_free_blocks * in_bs))
        in_kind="ext raw disk"
        ;;
    qcow2)
        have qemu-img || die "qemu-img is required for qcow2 images"
        have python3 || die "python3 is required for qcow2 images"
        vals=$(qcow_fields "$in_abs") || die "invalid qcow2 image: $in"
        set -- $vals
        in_size=$1
        in_used=$2
        in_free=$((in_size - in_used))
        [ "$in_free" -ge 0 ] || in_free=0
        in_kind="qcow2"
        ;;
esac

echo "input: $in_abs"
echo "kind: $in_kind"
echo "size: $in_size bytes"
echo "used: $in_used bytes"
echo "free: $in_free bytes"

workdir=$(mktemp -d "${out_dir}/.image-shrink.XXXXXX") ||
    die "cannot create a temporary copy in $out_dir"
work="$workdir/image"
log="$workdir/log"

case "$kind" in
    iso)
        if have xorriso; then
            echo "shrink: rebuilding compact ISO copy with xorriso"
            if ! xorriso -indev "$in_abs" -outdev "$work" >"$log" 2>&1; then
                cat "$log" >&2
                die "xorriso failed; no output written and original untouched"
            fi
        else
            cp -- "$in_abs" "$work"
            if [ "$in_mbr" -ne 0 ] || [ "$in_gpt" -ne 0 ]; then
                echo "shrink: skipped (xorriso not found; hybrid ISO copy kept intact)"
            elif [ "$in_size" -gt "$in_used" ]; then
                truncate -s "$in_used" -- "$work"
                echo "shrink: trimmed trailing padding on copy (xorriso not found)"
            else
                echo "shrink: skipped (xorriso not found; no trailing padding)"
            fi
        fi
        if [ "$in_boot" -gt 0 ]; then
            if ! python3 "$HERE/iso-check.py" "$work" --require-boot >"$log" 2>&1; then
                cat "$log" >&2
                die "shrunk ISO copy failed iso-check.py; no output written"
            fi
        else
            if ! python3 "$HERE/iso-check.py" "$work" >"$log" 2>&1; then
                cat "$log" >&2
                die "shrunk ISO copy failed iso-check.py; no output written"
            fi
        fi
        echo "verify: iso-check.py ok (no boot performed)"
        ;;
    disk)
        have e2fsck || die "e2fsck (e2fsprogs) is required to shrink disk images"
        have resize2fs || die "resize2fs (e2fsprogs) is required to shrink disk images"
        cp -- "$in_abs" "$work"
        echo "shrink: e2fsck -fy then resize2fs -M on copy"
        set +e
        e2fsck -fy "$work" >"$log" 2>&1
        rc=$?
        set -e
        case "$rc" in
            0|1) ;;
            *)
                cat "$log" >&2
                die "e2fsck failed on copy (exit $rc); no output written"
                ;;
        esac
        if ! resize2fs -M "$work" >"$log" 2>&1; then
            cat "$log" >&2
            die "resize2fs -M failed on copy; no output written"
        fi
        vals=$(ext_fields "$work") || die "shrunk copy is not a readable ext filesystem"
        set -- $vals
        new_blocks=$1
        new_bs=$3
        new_fs_bytes=$((new_blocks * new_bs))
        work_size=$(stat -c %s -- "$work")
        if [ "$work_size" -gt "$new_fs_bytes" ]; then
            truncate -s "$new_fs_bytes" -- "$work"
            echo "shrink: trimmed trailing bytes to filesystem size on copy"
        fi
        if ! e2fsck -fn "$work" >"$log" 2>&1; then
            cat "$log" >&2
            die "shrunk copy failed e2fsck -fn; no output written"
        fi
        echo "verify: e2fsck -fn ok (no mount or boot performed)"
        ;;
    qcow2)
        have qemu-img || die "qemu-img is required to shrink qcow2 images"
        echo "shrink: qemu-img convert -O qcow2 -c on copy"
        if ! qemu-img convert -f qcow2 -O qcow2 -c "$in_abs" "$work" >"$log" 2>&1; then
            cat "$log" >&2
            die "qemu-img convert failed; no output written and original untouched"
        fi
        if ! qemu-img check "$work" >"$log" 2>&1; then
            cat "$log" >&2
            die "shrunk qcow2 copy failed qemu-img check; no output written"
        fi
        vals=$(qcow_fields "$work") || die "shrunk copy is not readable by qemu-img"
        set -- $vals
        new_virtual=$1
        [ "$new_virtual" -eq "$in_size" ] ||
            die "shrunk qcow2 copy changed virtual size ($in_size -> $new_virtual); no output written"
        echo "verify: qemu-img check ok (no boot performed)"
        ;;
esac

new_size=$(stat -c %s -- "$work")
orig_after=$(sha256sum -- "$in_abs" | awk '{print $1}')
if [ "$orig_sha" != "$orig_after" ]; then
    die "original image changed during shrink; refusing to keep the result"
fi
echo "original: unchanged (sha256 $orig_sha)"
if [ "$new_size" -lt "$orig_size" ]; then
    echo "saved: $((orig_size - new_size)) bytes (copy $orig_size -> $new_size)"
elif [ "$new_size" -eq "$orig_size" ]; then
    echo "saved: 0 bytes (copy $new_size, already minimal or no gain)"
else
    echo "warning: copy is larger than input ($new_size > $orig_size)" >&2
fi

chmod --reference="$in_abs" "$work" 2>/dev/null || chmod 0644 "$work"
mv -- "$work" "$out_abs"

case "$kind" in
    iso)
        vals=$(iso_fields "$out_abs") ||
            die "output failed iso-check.py after move: $out_abs"
        set -- $vals
        out_size=$1
        out_used=$(($2 * $3))
        out_free=$((out_size - out_used))
        [ "$out_free" -ge 0 ] || out_free=0
        ;;
    disk)
        vals=$(ext_fields "$out_abs") ||
            die "output is not a readable ext filesystem: $out_abs"
        set -- $vals
        out_size=$(stat -c %s -- "$out_abs")
        out_used=$((($1 - $2) * $3))
        out_free=$(($2 * $3))
        ;;
    qcow2)
        vals=$(qcow_fields "$out_abs") ||
            die "output is not readable by qemu-img: $out_abs"
        set -- $vals
        out_size=$1
        out_used=$2
        out_free=$((out_size - out_used))
        [ "$out_free" -ge 0 ] || out_free=0
        ;;
esac

echo "output: $out_abs"
echo "output-size: $out_size bytes"
echo "output-used: $out_used bytes"
echo "output-free: $out_free bytes"
echo "result: ok"
