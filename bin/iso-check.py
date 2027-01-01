#!/usr/bin/env python3
"""Check an ISO 9660 image without mounting or booting it.

  iso-check.py halcora-full.iso
  iso-check.py halcora-full.iso --expect-label Halcora --require-boot --has boot/vmlinuz
  iso-check.py image.iso --list

Checks the volume descriptors, the primary volume label, that the declared
volume size is not larger than the file (a cut-off download), the El Torito
boot record and catalog when present, and detects a hybrid MBR/GPT.

Exit code 0 when the image is valid and every requested check passes, 1 when
the image is bad or a check fails, 2 on a usage error.
"""

import argparse
import json
import os
import struct
import sys

SECTOR = 2048
DESCRIPTOR_SCAN = 64


class IsoError(Exception):
    pass


def _u16le(buf, off):
    return struct.unpack_from("<H", buf, off)[0]


def _u32le(buf, off):
    return struct.unpack_from("<I", buf, off)[0]


def _read_at(f, offset, size):
    f.seek(offset)
    data = f.read(size)
    if len(data) != size:
        raise IsoError("short read at offset %d (wanted %d bytes, got %d)" % (offset, size, len(data)))
    return data


def _rock_ridge_name(system_use):
    """Read the Rock Ridge NM name if present, else None."""
    i = 0
    parts = []
    while i + 4 <= len(system_use):
        sig = system_use[i:i + 2]
        length = system_use[i + 2]
        if length < 4:
            break
        if sig == b"NM" and length >= 5:
            flags = system_use[i + 4]
            name = system_use[i + 5:i + length]
            parts.append(name)
            if not (flags & 0x01):  # not continued
                break
        i += length
    if not parts:
        return None
    return b"".join(parts).decode("utf-8", "replace")


def _dir_entries(f, lba, length, block_size):
    """Read directory entries from an extent. Returns list of dicts."""
    if length <= 0:
        return []
    data = _read_at(f, lba * block_size, length)
    entries = []
    pos = 0
    end = len(data)
    while pos + 34 <= end:
        rec_len = data[pos]
        if rec_len == 0:
            # Records never cross a logical sector; jump to the next one.
            next_sector = ((pos // block_size) + 1) * block_size
            if next_sector <= pos:
                break
            pos = next_sector
            continue
        if pos + rec_len > end or rec_len < 34:
            raise IsoError("bad directory record at byte %d" % pos)
        rec = data[pos:pos + rec_len]
        name_len = rec[32]
        raw_name = rec[33:33 + name_len]
        extent = _u32le(rec, 2)
        size = _u32le(rec, 10)
        flags = rec[25]
        su_off = 33 + name_len + ((name_len + 1) % 2)
        rr_name = _rock_ridge_name(rec[su_off:]) if su_off < rec_len else None
        if raw_name not in (b"\x00", b"\x01"):
            if rr_name is not None:
                name = rr_name
            else:
                name = raw_name.decode("ascii", "replace").split(";")[0].rstrip(".")
            entries.append({
                "name": name,
                "lba": extent,
                "size": size,
                "is_dir": bool(flags & 0x02),
            })
        pos += rec_len
    return entries


def _find_path(f, root_lba, root_size, block_size, path):
    parts = [p for p in path.replace("\\", "/").split("/") if p and p != "."]
    if not parts:
        return None
    lba, size = root_lba, root_size
    found = None
    for idx, want in enumerate(parts):
        entries = _dir_entries(f, lba, size, block_size)
        found = None
        for e in entries:
            if e["name"] == want:
                found = e
                break
        if found is None:
            return None
        if idx < len(parts) - 1:
            if not found["is_dir"]:
                return None
            lba, size = found["lba"], found["size"]
    return found


def _parse_boot_catalog(f, lba, block_size):
    cat = _read_at(f, lba * block_size, block_size)
    if cat[0] != 0x01:
        raise IsoError("El Torito boot catalog validation entry missing at LBA %d" % lba)
    words = struct.unpack_from("<16H", cat, 0)
    if sum(words) & 0xFFFF != 0:
        raise IsoError("El Torito boot catalog validation checksum is wrong")
    if cat[30:32] != b"\x55\xaa":
        raise IsoError("El Torito boot catalog validation key is wrong")
    entries = []
    off = 32
    while off + 32 <= len(cat):
        first = cat[off]
        if first == 0x00 and cat[off + 1:off + 32] == b"\x00" * 31:
            break
        if first not in (0x88, 0x00):
            break
        media = cat[off + 1]
        count = _u16le(cat, off + 6)
        load_rba = _u32le(cat, off + 8)
        entries.append({
            "bootable": first == 0x88,
            "media_type": media,
            "load_sectors": count,
            "load_lba": load_rba,
        })
        off += 32
        if first == 0x88 and count == 0:
            pass
    media_names = {0: "no-emulation", 1: "floppy-1.2MB", 2: "floppy-1.44MB", 3: "floppy-2.88MB", 4: "hard-disk", 5: "cdrom"}
    for e in entries:
        e["media"] = media_names.get(e["media_type"] & 0x0F, "type-%d" % e["media_type"])
    return entries


def inspect_iso(path, wants=()):
    try:
        size = os.path.getsize(path)
    except OSError as e:
        raise IsoError("cannot read %s: %s" % (path, e))
    if size < 17 * SECTOR:
        raise IsoError("file is too small (%d bytes) to be an ISO 9660 image" % size)

    info = {
        "path": path,
        "size": size,
        "label": "",
        "volume_blocks": 0,
        "block_size": 0,
        "el_torito": False,
        "boot_catalog_lba": None,
        "boot_entries": [],
        "hybrid_mbr": False,
        "hybrid_gpt": False,
        "top_level": [],
        "files": 0,
        "dirs": 0,
    }
    with open(path, "rb") as f:
        pvd = None
        torito = None
        for i in range(16, min(16 + DESCRIPTOR_SCAN, size // SECTOR)):
            sec = _read_at(f, i * SECTOR, SECTOR)
            if sec[1:6] != b"CD001":
                if i == 16:
                    raise IsoError("not an ISO 9660 image: no CD001 signature at sector 16")
                break
            typ = sec[0]
            if typ == 255:
                break
            if typ == 1 and pvd is None:
                pvd = sec
            if typ == 0 and sec[7:40].startswith(b"EL TORITO SPECIFICATION"):
                torito = sec
        if pvd is None:
            raise IsoError("image has no ISO 9660 primary volume descriptor")

        label = pvd[40:72].decode("ascii", "replace").rstrip(" \x00")
        vol_blocks_le = _u32le(pvd, 80)
        vol_blocks_be = struct.unpack_from(">I", pvd, 84)[0]
        if vol_blocks_le != vol_blocks_be:
            raise IsoError("volume space size is not a valid both-endian value")
        block_size = _u16le(pvd, 128)
        if block_size != SECTOR:
            raise IsoError("unsupported logical block size %d (expected 2048)" % block_size)
        if vol_blocks_le == 0:
            raise IsoError("volume space size is zero")
        declared = vol_blocks_le * block_size
        if declared > size:
            raise IsoError("image is truncated: volume says %d bytes, file has %d" % (declared, size))
        root = pvd[156:156 + 34]
        root_lba = _u32le(root, 2)
        root_size = _u32le(root, 10)

        info.update({
            "label": label,
            "volume_blocks": vol_blocks_le,
            "block_size": block_size,
            "root_lba": root_lba,
            "root_size": root_size,
        })

        if torito is not None:
            catalog_lba = _u32le(torito, 71)
            info["el_torito"] = True
            info["boot_catalog_lba"] = catalog_lba
            info["boot_entries"] = _parse_boot_catalog(f, catalog_lba, block_size)

        # Hybrid boot signatures: MBR partition table / GPT header.
        head = _read_at(f, 0, 512)
        if head[510:512] == b"\x55\xaa" and any(head[446:510]):
            info["hybrid_mbr"] = True
        if size >= 1024:
            f.seek(512)
            if f.read(8) == b"EFI PART":
                info["hybrid_gpt"] = True

        top = _dir_entries(f, root_lba, root_size, block_size)
        info["top_level"] = sorted(e["name"] + ("/" if e["is_dir"] else "") for e in top)

        # Count files/dirs for a quick summary (bounded walk).
        files = 0
        dirs = 0
        stack = [(root_lba, root_size, 0)]
        while stack:
            lba, length, depth = stack.pop()
            for e in _dir_entries(f, lba, length, block_size):
                if e["is_dir"]:
                    dirs += 1
                    if depth < 8:
                        stack.append((e["lba"], e["size"], depth + 1))
                else:
                    files += 1
        info["files"] = files
        info["dirs"] = dirs
        info["found"] = {p: _find_path(f, root_lba, root_size, block_size, p) for p in wants}
        return info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("iso", help="ISO file to check")
    ap.add_argument("--expect-label", help="fail unless the volume ID matches this text exactly")
    ap.add_argument("--require-boot", action="store_true", help="fail unless an El Torito boot record is present")
    ap.add_argument("--has", action="append", default=[], metavar="PATH",
                    help="fail unless this file or folder exists inside the ISO (can repeat)")
    ap.add_argument("--list", action="store_true", help="list top-level names")
    ap.add_argument("--json", action="store_true", help="print a JSON summary")
    a = ap.parse_args(argv)

    try:
        info = inspect_iso(a.iso, wants=a.has)
    except IsoError as e:
        print("ISO CHECK FAILED: %s" % e, file=sys.stderr)
        return 1

    errors = []
    if a.expect_label is not None and info["label"] != a.expect_label:
        errors.append("volume label is %r, expected %r" % (info["label"], a.expect_label))
    if a.require_boot:
        if not info["el_torito"]:
            errors.append("no El Torito boot record (image is not bootable)")
        elif not any(e["bootable"] for e in info["boot_entries"]):
            errors.append("El Torito boot record has no bootable entry")
    for want in a.has:
        if info["found"].get(want) is None:
            errors.append("missing inside image: %s" % want)

    bootable = sum(1 for e in info["boot_entries"] if e["bootable"])
    if a.json:
        out = {k: v for k, v in info.items() if k not in ("found",)}
        out["ok"] = not errors
        out["errors"] = errors
        print(json.dumps(out, indent=2, sort_keys=True))
    else:
        print("ISO:", info["path"])
        print("size: %d bytes (%d sectors of %d)" % (info["size"], info["volume_blocks"], info["block_size"]))
        print("label: %s" % info["label"])
        if info["el_torito"]:
            media = ", ".join(sorted(set(e["media"] for e in info["boot_entries"]))) or "none"
            print("el torito: yes (catalog LBA %d, %d bootable entr%s, %s)" % (
                info["boot_catalog_lba"], bootable, "y" if bootable == 1 else "ies", media))
        else:
            print("el torito: no")
        print("hybrid: mbr %s, gpt %s" % ("yes" if info["hybrid_mbr"] else "no",
                                         "yes" if info["hybrid_gpt"] else "no"))
        print("contents: %d file(s), %d folder(s)" % (info["files"], info["dirs"]))
        if a.list:
            for name in info["top_level"]:
                print("  " + name)
        if errors:
            for e in errors:
                print("ISO CHECK FAILED: %s" % e, file=sys.stderr)
        else:
            print("ISO CHECK OK")

    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
