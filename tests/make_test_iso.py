#!/usr/bin/env python3
"""Build a minimal bootable ISO 9660 + El Torito image in pure Python.

Used by the iso-check tests, release-check tests and the QEMU boot proof, so
none of them need xorriso, genisoimage or root.

  make_test_iso.py out.iso [--label OSKIT_TEST] [--no-boot] [--marker TEXT]
"""

import argparse
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_test_boot  # noqa: E402

SECTOR = 2048


def both16(v):
    return struct.pack("<H", v) + struct.pack(">H", v)


def both32(v):
    return struct.pack("<I", v) + struct.pack(">I", v)


def dir_record(name, lba, size, is_dir):
    rec = bytearray()
    rec += b"\x00"          # length placeholder
    rec += b"\x00"          # extended attribute length
    rec += both32(lba)
    rec += both32(size)
    rec += bytes([126, 1, 1, 0, 0, 0, 0])   # recording date/time
    rec += bytes([0x02 if is_dir else 0x00])
    rec += bytes([0, 0])
    rec += both16(1)
    rec += bytes([len(name)])
    rec += name
    if len(name) % 2 == 0:
        rec += b"\x00"
    rec[0] = len(rec)
    return bytes(rec)


def make_iso(label="OSKIT_TEST", boot=True, file_name="HELLO.TXT", file_data=b"hello\n"):
    """Return the bytes of a small valid ISO 9660 image.

    Layout: 0-15 system area, 16 PVD, 17 El Torito boot record (when boot),
    18 terminator, 19 root directory, 20 boot catalog, 21 boot image,
    22 data file. Root directory and boot records point at each sector.
    """
    pvd_sec = 16
    torito_sec = 17 if boot else None
    term_sec = 18 if boot else 17
    root_sec = 19
    catalog_sec = 20 if boot else None
    boot_sec = 21 if boot else None
    data_sec = 22 if boot else 20
    total = data_sec + 1

    boot_img = make_test_boot.boot_image()
    file_bytes = file_data
    file_rec_name = (file_name.upper() + ";1").encode("ascii")
    if len(file_rec_name) > 64:
        raise ValueError("file name too long")

    root = b""
    root += dir_record(b"\x00", root_sec, SECTOR, True)
    root += dir_record(b"\x01", root_sec, SECTOR, True)
    if boot:
        root += dir_record(b"BOOT.BIN;1", boot_sec, 512, False)
    root += dir_record(file_rec_name, data_sec, len(file_bytes), False)
    root = root.ljust(SECTOR, b"\x00")

    # Primary volume descriptor.
    pvd = bytearray(SECTOR)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[6] = 1
    pvd[8:40] = b" " * 32
    pvd[40:72] = label.encode("ascii")[:32].ljust(32, b" ")
    pvd[80:88] = both32(total)
    pvd[120:124] = both16(1)
    pvd[124:128] = both16(1)
    pvd[128:132] = both16(SECTOR)
    pvd[132:140] = both32(10)        # path table size (not used by iso-check)
    pvd[140:144] = struct.pack("<I", 0)
    pvd[148:152] = struct.pack(">I", 0)
    pvd[156:190] = dir_record(b"\x00", root_sec, SECTOR, True)
    pvd[190:318] = b" " * 128
    pvd[318:446] = b" " * 128
    pvd[446:574] = b" " * 128
    pvd[574:702] = b" " * 128
    pvd[702:739] = b" " * 37
    pvd[739:776] = b" " * 37
    pvd[776:813] = b" " * 37
    pvd[813:830] = b"0" * 17
    pvd[830:847] = b"0" * 17
    pvd[847:864] = b"0" * 16 + b"\x00"
    pvd[864:881] = b"0" * 16 + b"\x00"
    pvd[881] = 1

    sectors = [bytearray(SECTOR) for _ in range(total)]
    sectors[pvd_sec] = pvd

    if boot:
        torito = bytearray(SECTOR)
        torito[0] = 0
        torito[1:6] = b"CD001"
        torito[6] = 1
        ident = b"EL TORITO SPECIFICATION"
        torito[7:7 + len(ident)] = ident
        torito[71:75] = struct.pack("<I", catalog_sec)
        sectors[torito_sec] = torito

        cat = bytearray(SECTOR)
        cat[0] = 1                 # validation entry header id
        cat[1] = 0                 # x86 platform
        cat[4:28] = b"os-kit qemu boot test".ljust(24, b"\x00")
        cat[30] = 0x55
        cat[31] = 0xAA
        words = struct.unpack_from("<16H", cat, 0)
        checksum = (-sum(words)) & 0xFFFF
        struct.pack_into("<H", cat, 28, checksum)
        # Initial/default entry: bootable, no emulation, 1 sector (512 bytes).
        cat[32] = 0x88
        cat[33] = 0
        cat[34:36] = struct.pack("<H", 0)
        cat[36] = 0
        cat[37] = 0
        cat[38:40] = struct.pack("<H", 1)
        cat[40:44] = struct.pack("<I", boot_sec)
        sectors[catalog_sec] = cat
        sectors[boot_sec][:len(boot_img)] = boot_img

    term = bytearray(SECTOR)
    term[0] = 255
    term[1:6] = b"CD001"
    term[6] = 1
    sectors[term_sec] = term
    sectors[root_sec] = root
    sectors[data_sec][:len(file_bytes)] = file_bytes

    return b"".join(bytes(s) for s in sectors)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--label", default="OSKIT_TEST")
    ap.add_argument("--no-boot", action="store_true")
    ap.add_argument("--marker", default=None, help="optional text file content instead of hello")
    a = ap.parse_args()
    data = make_iso(label=a.label, boot=not a.no_boot,
                    file_data=(a.marker or "hello\n").encode("utf-8"))
    with open(a.out, "wb") as f:
        f.write(data)
    print("wrote %s (%d bytes, %d sectors)" % (a.out, len(data), len(data) // SECTOR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
