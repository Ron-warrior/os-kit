#!/usr/bin/env python3
"""Tests for bin/iso-check.py and release assets, using synthetic ISOs."""

import importlib.util
import io
import os
import struct
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import make_test_iso  # noqa: E402

spec = importlib.util.spec_from_file_location("iso_check", os.path.join(HERE, "..", "bin", "iso-check.py"))
ic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ic)

failures = 0


def check(cond, label):
    global failures
    if not cond:
        failures += 1
        print("FAIL:", label)
    else:
        print("ok:", label)


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            rc = ic.main(argv)
        except SystemExit as e:
            rc = e.code if isinstance(e.code, int) else 2
    return rc, out.getvalue(), err.getvalue()


with tempfile.TemporaryDirectory() as d:
    iso = os.path.join(d, "boot.iso")
    with open(iso, "wb") as f:
        f.write(make_test_iso.make_iso(label="OSKIT_TEST"))

    info = ic.inspect_iso(iso, wants=["HELLO.TXT", "BOOT.BIN", "missing.txt"])
    check(info["label"] == "OSKIT_TEST", "volume label read")
    check(info["el_torito"] is True and info["boot_catalog_lba"] == 20, "El Torito record found")
    len_entries = len(info["boot_entries"])
    check(len_entries == 1 and info["boot_entries"][0]["bootable"], "boot catalog has a bootable entry")
    check(info["boot_entries"][0]["media"] == "no-emulation", "boot media type read")
    check(info["boot_entries"][0]["load_lba"] == 21, "boot image LBA read")
    check(info["found"]["HELLO.TXT"] is not None and info["found"]["BOOT.BIN"] is not None, "--has finds files")
    check(info["found"]["missing.txt"] is None, "--has reports missing file")
    check(info["files"] == 2 and info["dirs"] == 0, "file and folder counts")
    check(info["hybrid_mbr"] is False and info["hybrid_gpt"] is False, "plain ISO has no hybrid boot")

    rc, out, err = run_main([iso, "--require-boot", "--expect-label", "OSKIT_TEST", "--has", "HELLO.TXT", "--has", "BOOT.BIN"])
    check(rc == 0 and "ISO CHECK OK" in out, "CLI accepts valid bootable ISO")
    rc, out, err = run_main([iso, "--list", "--json"])
    check(rc == 0 and '"label": "OSKIT_TEST"' in out and "boot_entries" in out, "CLI JSON output")
    rc, out, err = run_main([iso, "--expect-label", "WRONG"])
    check(rc == 1 and "expected 'WRONG'" in err, "CLI rejects wrong label")
    rc, out, err = run_main([iso, "--has", "NOPE.TXT"])
    check(rc == 1 and "missing inside image" in err, "CLI rejects missing --has path")
    rc, out, err = run_main([iso, "--require-boot", "--list"])
    check(out.count("  ") >= 2 and "BOOT.BIN" in out, "--list prints top-level names")

    plain = os.path.join(d, "plain.iso")
    with open(plain, "wb") as f:
        f.write(make_test_iso.make_iso(label="PLAIN", boot=False))
    rc, out, err = run_main([plain, "--expect-label", "PLAIN"])
    check(rc == 0 and "el torito: no" in out, "non-bootable ISO passes without --require-boot")
    rc, out, err = run_main([plain, "--require-boot"])
    check(rc == 1 and "no El Torito" in err, "non-bootable ISO fails --require-boot")

    # Truncated download: declared volume size is larger than the file.
    trunc = os.path.join(d, "trunc.iso")
    raw = open(iso, "rb").read()
    with open(trunc, "wb") as f:
        f.write(raw[:10000])
    rc, out, err = run_main([trunc])
    check(rc == 1 and "too small" in err, "cut-off ISO fails")
    with open(trunc, "wb") as f:
        f.write(raw[:-2048])
    rc, out, err = run_main([trunc])
    check(rc == 1 and "truncated" in err, "ISO missing its last sector fails")
    bad = os.path.join(d, "bad.iso")
    with open(bad, "wb") as f:
        f.write(b"not an iso at all" * 5000)
    rc, out, err = run_main([bad])
    check(rc == 1 and "CD001" in err, "non-ISO file fails")
    with open(bad, "wb") as f:
        f.write(b"")
    rc, out, err = run_main([bad])
    check(rc == 1, "empty file fails")

    # Corrupt El Torito catalog checksum.
    corrupt = bytearray(raw)
    off = 20 * 2048
    corrupt[off + 30] ^= 0xFF
    corrupt_path = os.path.join(d, "corrupt.iso")
    with open(corrupt_path, "wb") as f:
        f.write(corrupt)
    rc, out, err = run_main([corrupt_path, "--require-boot"])
    check(rc == 1 and "validation" in err.lower(), "bad boot catalog checksum fails")

    # Hybrid MBR signature in the system area is detected.
    hybrid = bytearray(raw)
    hybrid[510:512] = b"\x55\xaa"
    hybrid[446] = 0x80
    hybrid[450] = 0x83
    hybrid_path = os.path.join(d, "hybrid.iso")
    with open(hybrid_path, "wb") as f:
        f.write(hybrid)
    info = ic.inspect_iso(hybrid_path)
    check(info["hybrid_mbr"] is True, "hybrid MBR detected")
    gpt = bytearray(raw)
    gpt[512:520] = b"EFI PART"
    gpt_path = os.path.join(d, "gpt.iso")
    with open(gpt_path, "wb") as f:
        f.write(gpt)
    check(ic.inspect_iso(gpt_path)["hybrid_gpt"] is True, "hybrid GPT detected")

    # Missing argument is a usage error.
    rc, out, err = run_main([])
    check(rc == 2, "usage error exits 2")

if failures:
    print("%d iso-check test(s) failed" % failures)
    sys.exit(1)
print("iso-check tests passed")
sys.exit(0)
