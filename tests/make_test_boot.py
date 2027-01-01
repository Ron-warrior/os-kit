#!/usr/bin/env python3
"""Build a tiny 512-byte x86 boot sector for boot-proof tests.

The sector sets up COM1, prints OSKIT_QEMU_BOOT_OK to the serial port and the
VGA text buffer, then halts. It needs no assembler, kernel or initramfs.

  make_test_boot.py out.img
"""

import base64
import sys

MARKER = "OSKIT_QEMU_BOOT_OK"

# 16-bit real-mode boot sector, assembled once (see docs in README).
_BOOT_B64 = (
    "+jHAjtiOwI7QvAB8+7r7A7CA7rr4A7AB7rr5AzDA7rr7A7AD7r5VfKyEwHQNtA67BwDNELr4A+7r7r5VfL8AuLgAuI7AMf+0D6yEwHQDq+v4+vTr/E9TS0lUX1FFTVVfQk9PVF9PSwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVao="
)


def boot_image():
    data = base64.b64decode(_BOOT_B64)
    assert len(data) == 512, len(data)
    assert data[510:512] == b"\x55\xaa"
    assert MARKER.encode("ascii") + b"\x00" in data
    return data


def main():
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        print("usage: make_test_boot.py out.img", file=sys.stderr)
        return 2
    with open(sys.argv[1], "wb") as f:
        f.write(boot_image())
    print("wrote %s (512 bytes)" % sys.argv[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
