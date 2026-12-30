#!/usr/bin/env python3
"""Checks for qemu-boot.py that need no QEMU: quoting, keyboard mapping, OVMF pairing."""

import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("qemu_boot", os.path.join(HERE, "..", "bin", "qemu-boot.py"))
qb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qb)

# A path with a space must be quoted, or the monitor splits it into two arguments.
q = qb.hmp_quote("/tmp/my shots/01 first.png")
assert q.startswith('"') and q.endswith('"'), q
assert "my shots" in q, q
print("quote ok")

# Every printable character we send must map to a QEMU key name.
for ch in "abc XYZ 0123 -_=+.,/;'[]\\`!?@#":
    if ch in qb.KEYS:
        continue
    if ch.isalpha() or ch.isdigit():
        continue
    assert ch in qb.SHIFTED, "no key for %r" % ch
print("key map ok")

# The VARS file is found next to the CODE file it is passed with.
with tempfile.TemporaryDirectory() as d:
    code = os.path.join(d, "OVMF_CODE.4m.fd")
    varsf = os.path.join(d, "OVMF_VARS.4m.fd")
    open(code, "wb").close()
    open(varsf, "wb").close()
    assert qb.sibling_vars(code) == varsf, qb.sibling_vars(code)
print("ovmf pair ok")

print("qemu-boot tests passed")
sys.exit(0)
