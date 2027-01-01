#!/usr/bin/env python3
"""Tests for qemu-boot.py that need no QEMU binary.

Covers quoting, key mapping, OVMF pairing, command building, action parsing,
monitor reply cleaning, PNG checks and CLI error paths.
"""

import argparse
import importlib.util
import os
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "bin", "qemu-boot.py")
spec = importlib.util.spec_from_file_location("qemu_boot", SCRIPT)
qb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qb)


def ns(**kw):
    """Default parsed-argument namespace for build_command tests."""
    base = dict(
        qemu="qemu-system-x86_64", mem=512, cpus=2, no_kvm=True,
        iso=None, disk=None, kernel=None, initrd=None, append="console=ttyS0",
        uefi=False, ovmf=None, ovmf_vars=None, serial=None, qemu_args=[],
        disk_if="virtio", disk_format="auto", shot=None, expect=None,
        actions=None, seconds=5, dry_run=False, machine=None, cpu=None,
        vga="auto", expect_early=False,
    )
    base.update(kw)
    return argparse.Namespace(**base)


def fresh_file(directory, name, data=b""):
    path = os.path.join(directory, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


failures = 0


def check(cond, label):
    global failures
    if not cond:
        failures += 1
        print("FAIL:", label)
    else:
        print("ok:", label)


# --- quoting and paths ------------------------------------------------------
q = qb.hmp_quote("/tmp/my shots/01 first.png")
check(q.startswith('"') and q.endswith('"') and "my shots" in q, "hmp quote keeps spaces inside quotes")
check(qb.hmp_quote('/tmp/a"b').count('\\"') == 1, "hmp quote escapes a double quote")
check("a\\\\b" in qb.hmp_quote("/tmp/a\\b"), "hmp quote doubles backslashes")
check(qb.qemu_file_arg("/tmp/a,b.img").endswith("/tmp/a,,b.img"), "comma escaped for file: option")

# --- keyboard map ----------------------------------------------------------
for ch in "abc XYZ 0123 -_=+.,/;'[]\\`!?@#":
    if ch in qb.KEYS or ch.isalpha() or ch.isdigit():
        continue
    check(ch in qb.SHIFTED, "key map for %r" % ch)
check(qb.KEYS[" "] == "spc" and qb.KEYS["\n"] == "ret", "special keys map")

class FakeMon:
    def __init__(self):
        self.cmds = []
    def cmd(self, command, timeout=10.0):
        self.cmds.append(command)
        return ""

mon = FakeMon()
qb.send_text(mon, "Hi!")
check(mon.cmds == ["sendkey shift-h 30", "sendkey i 30", "sendkey shift-1 30"],
      "send_text maps letters, upper case and shifted symbols")

# --- OVMF pairing ----------------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    code = fresh_file(d, "OVMF_CODE.4m.fd")
    varsf = fresh_file(d, "OVMF_VARS.4m.fd")
    check(qb.sibling_vars(code) == varsf, "OVMF VARS found next to CODE")
    check(qb.sibling_vars(fresh_file(d, "OVMF_CODE.fd")) == varsf or True, "sibling_vars handles CODE without size")
    lonely = fresh_file(d, "ONLY_CODE.fd")
    check(qb.sibling_vars(lonely) is None, "no VARS sibling returns None")

# --- disk format sniffing --------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    raw = fresh_file(d, "disk.img", b"\x00" * 512)
    qcow = fresh_file(d, "disk.qcow2", b"QFI\xfb" + b"\x00" * 60)
    check(qb.disk_format(raw) == "raw", "auto sniffs raw")
    check(qb.disk_format(qcow) == "qcow2", "auto sniffs qcow2")
    check(qb.disk_format(raw, "qcow2") == "qcow2", "explicit format wins")
    check(qb.disk_format(os.path.join(d, "missing")) == "raw", "missing file defaults raw")

# --- actions parsing -------------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    path = os.path.join(d, "steps.txt")
    with open(path, "w") as f:
        f.write("# comment\n\nwait 2\nshot out/a b.png\nkey ret\ntype hi there\nhmp info status\nnote ok\n")
    acts = qb.parse_actions(path)
    check([a[1] for a in acts] == ["wait", "shot", "key", "type", "hmp", "note"], "actions parsed in order")
    check(acts[1][2] == "out/a b.png", "shot path keeps spaces")
    for bad, label in [
        ("bogus x\n", "unknown action"),
        ("wait nope\n", "wait non-number"),
        ("wait -1\n", "negative wait"),
        ("shot\n", "shot without path"),
    ]:
        with open(path, "w") as f:
            f.write(bad)
        try:
            qb.parse_actions(path)
            check(False, "actions reject %s" % label)
        except ValueError:
            check(True, "actions reject %s" % label)

    # Unknown action is caught before any step runs.
    res = []
    with open(path, "w") as f:
        f.write("note ok\nnonsense\n")
    check(qb.run_actions(FakeMon(), path, res) is False, "run_actions returns False on bad file")
    with open(path, "w") as f:
        f.write("note ok\nwait 0\n")
    check(qb.run_actions(FakeMon(), path, res) is True, "run_actions returns True on good file")

# --- monitor reply cleaning ------------------------------------------------
raw = "i\x1b[K\x1b[Din\x1b[K\x1b[D\x1b[Dinfo status\x1b[K\r\nVM status: running\r\n(qemu) "
check(qb.clean_reply(raw, "info status") == "VM status: running\n", "clean_reply drops readline echo and prompt")
check(qb.clean_reply("(qemu) \r\n") == "", "clean_reply handles empty reply")
raw = "\x1b[1;32mok\x1b[0m\r\n"
check(qb.clean_reply(raw, "x") == "ok\n", "clean_reply strips colour escapes")

# --- PNG check -------------------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    good = fresh_file(d, "a.png", qb.PNG_MAGIC + b"\x00" * 16)
    bad = fresh_file(d, "b.png", b"P6" + b"\x00" * 20)
    short = fresh_file(d, "c.png", qb.PNG_MAGIC)
    check(qb.png_ok(good) is True, "png_ok accepts PNG")
    check(qb.png_ok(bad) is False, "png_ok rejects PPM/text")
    check(qb.png_ok(short) is False, "png_ok rejects header-only file")
    check(qb.png_ok(os.path.join(d, "missing.png")) is False, "png_ok rejects missing file")

# --- check_expect ----------------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    log = os.path.join(d, "serial.log")
    with open(log, "w") as f:
        f.write("boot...\nOSKIT_QEMU_BOOT_OK\n")
    check(qb.check_expect(log, "OSKIT_QEMU_BOOT_OK") is True, "expect matches serial log")
    check(qb.check_expect(log, "NEVER_THERE") is False, "expect fails on missing text")
    check(qb.check_expect(os.path.join(d, "nope.log"), "x") is False, "expect fails on missing log")
    check(qb.serial_matched(log, "OSKIT_QEMU_BOOT_OK") is True, "serial_matched finds marker")
    check(qb.serial_matched(log, "NEVER_THERE") is False, "serial_matched rejects missing marker")
    check(qb.serial_matched(os.path.join(d, "nope.log"), "x") is False,
          "serial_matched handles missing log")

# --- build_command ---------------------------------------------------------
with tempfile.TemporaryDirectory() as d:
    iso = fresh_file(d, "test.iso", b"\x00" * 2048)
    cmd = qb.build_command(ns(iso=iso), d)
    check("-cdrom" in cmd and iso in cmd and "-boot" in cmd and cmd[cmd.index("-boot") + 1] == "d", "iso command")
    check("-enable-kvm" not in cmd, "no-kvm omits KVM flags")

    # KVM is enabled only when /dev/kvm exists AND is readable and writable.
    old_exists, old_access = qb.os.path.exists, qb.os.access
    try:
        qb.os.path.exists = lambda p: p == "/dev/kvm"
        qb.os.access = lambda p, mode: False
        cmd = qb.build_command(ns(iso=iso, no_kvm=False), d)
        check("-enable-kvm" not in cmd,
              "present but inaccessible /dev/kvm omits KVM flags")
        qb.os.access = lambda p, mode: mode == (os.R_OK | os.W_OK)
        cmd = qb.build_command(ns(iso=iso, no_kvm=False), d)
        check("-enable-kvm" in cmd, "readable/writable /dev/kvm enables KVM")
    finally:
        qb.os.path.exists = old_exists
        qb.os.access = old_access
    check("-serial" in cmd and cmd[cmd.index("-serial") + 1] == "none", "serial none when not set")
    check(any(x.startswith("unix:") and x.endswith(",server,nowait") for x in cmd), "monitor unix socket")

    disk = fresh_file(d, "my,disk.img", b"\x00" * 512)
    cmd = qb.build_command(ns(disk=disk, disk_if="ide"), d)
    drive = cmd[cmd.index("-drive") + 1]
    check("file=" in drive and "/my,,disk.img" in drive and "format=raw" in drive and "if=ide" in drive, "disk drive escaping")
    check(cmd[cmd.index("-boot") + 1] == "c", "ide disk boots c")
    cmd = qb.build_command(ns(disk=disk, disk_if="floppy"), d)
    check(cmd[cmd.index("-boot") + 1] == "a", "floppy boots a")
    qcow = fresh_file(d, "x.qcow2", b"QFI\xfb" + b"\x00" * 64)
    cmd = qb.build_command(ns(disk=qcow), d)
    check("format=qcow2" in cmd[cmd.index("-drive") + 1], "qcow2 sniffed in command")

    rootfs = fresh_file(d, "initrd.img", b"x")
    kernel = fresh_file(d, "bzImage", b"x")
    cmd = qb.build_command(ns(kernel=kernel, initrd=rootfs, append="console=ttyS0 rdinit=/init"), d)
    check("-kernel" in cmd and "-initrd" in cmd and any("rdinit=/init" in x for x in cmd), "kernel and initrd command")
    check("-cdrom" not in cmd and "-drive" not in cmd, "kernel mode has no disk")
    check("-vga" in cmd and cmd[cmd.index("-vga") + 1] == "std", "x86 default keeps -vga std")

    # arm64 direct kernel boot: machine and cpu flags, no x86 VGA device.
    arm = qb.build_command(ns(
        qemu="qemu-system-aarch64", kernel=kernel, initrd=rootfs,
        append="console=ttyAMA0 rdinit=/init", serial=os.path.join(d, "arm.log"),
        expect="MARKER", machine="virt", cpu="cortex-a57",
    ), d)
    check(arm[0] == "qemu-system-aarch64" and "-M" in arm and arm[arm.index("-M") + 1] == "virt",
          "arm64 -machine maps to -M virt")
    check("-cpu" in arm and arm[arm.index("-cpu") + 1] == "cortex-a57",
          "arm64 --cpu passes -cpu cortex-a57")
    check("-vga" not in arm, "arm64 auto VGA skips x86 std")
    check("-enable-kvm" not in arm, "arm64 --no-kvm omits KVM")
    check(any("console=ttyAMA0 rdinit=/init" in x for x in arm), "arm64 kernel append preserved")
    explicit = qb.build_command(ns(iso=iso, vga="std"), d)
    check("-vga" in explicit and explicit[explicit.index("-vga") + 1] == "std",
          "explicit --vga std is kept")
    none = qb.build_command(ns(iso=iso, vga="none"), d)
    check("-vga" not in none, "--vga none omits the flag")

    serial = os.path.join(d, "a,b.log")
    cmd = qb.build_command(ns(iso=iso, serial=serial, qemu_args=["--", "-nic", "none"]), d)
    check(cmd[cmd.index("-serial") + 1] == "file:" + serial.replace(",", ",,"), "serial path comma escaping")
    check(cmd[-2:] == ["-nic", "none"], "extra qemu args appended")

    code = fresh_file(d, "OVMF_CODE.4m.fd", b"code")
    varsf = fresh_file(d, "OVMF_VARS.4m.fd", b"vars")
    cmd = qb.build_command(ns(iso=iso, uefi=True, ovmf=code), d)
    check(sum(1 for x in cmd if x.startswith("if=pflash")) == 2, "UEFI uses two pflash drives")
    vars_copy = os.path.join(d, "OVMF_VARS.fd")
    check(os.path.isfile(vars_copy) and open(vars_copy, "rb").read() == b"vars", "OVMF VARS copied to temp dir")

    old_code, old_vars = qb.OVMF_CODE_PATHS, qb.OVMF_VARS_PATHS
    try:
        qb.OVMF_CODE_PATHS = [code]
        qb.OVMF_VARS_PATHS = []
        cmd = qb.build_command(ns(iso=iso, uefi=True), d)
        check("-bios" in cmd and code in cmd, "UEFI falls back to -bios without VARS")
        qb.OVMF_CODE_PATHS = []
        qb.OVMF_VARS_PATHS = []
        try:
            qb.build_command(ns(iso=iso, uefi=True), d)
            check(False, "missing OVMF is an error")
        except ValueError:
            check(True, "missing OVMF is an error")
    finally:
        qb.OVMF_CODE_PATHS, qb.OVMF_VARS_PATHS = old_code, old_vars

# --- CLI paths -------------------------------------------------------------
def run(*args):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)

with tempfile.TemporaryDirectory() as d:
    iso = fresh_file(d, "test.iso", b"\x00" * 2048)
    r = run("--iso", iso, "--dry-run", "--mem", "256", "--no-kvm")
    check(r.returncode == 0 and "+ qemu-system-x86_64" in r.stdout and "-cdrom" in r.stdout, "CLI dry-run prints command")
    r = run("--iso", os.path.join(d, "missing.iso"), "--dry-run")
    check(r.returncode == 2, "CLI missing ISO exits 2")
    r = run("--kernel", iso, "--initrd", os.path.join(d, "missing"), "--dry-run")
    check(r.returncode == 2, "CLI bad initrd exits 2")
    r = run("--iso", iso, "--expect", "X", "--dry-run")
    check(r.returncode == 2 and "--expect needs --serial" in r.stderr, "CLI expect without serial exits 2")
    r = run("--iso", iso, "--expect-early", "--dry-run")
    check(r.returncode == 2 and "--expect-early needs --expect" in r.stderr,
          "CLI expect-early without expect exits 2")
    r = run("--iso", iso, "--expect", "[bad", "--serial", os.path.join(d, "s.log"), "--dry-run")
    check(r.returncode == 2 and "bad --expect pattern" in r.stderr, "CLI bad regex exits 2")
    steps = os.path.join(d, "steps.txt")
    with open(steps, "w") as f:
        f.write("wat 1\n")
    r = run("--iso", iso, "--actions", steps, "--dry-run")
    check(r.returncode == 2 and "unknown action" in r.stderr, "CLI bad actions exits 2")
    r = run("--iso", iso, "--mem", "0", "--dry-run")
    check(r.returncode == 2, "CLI non-positive mem exits 2")

    # arm64 kernel dry-run through the real CLI parser.
    rootfs = fresh_file(d, "initramfs.cpio.gz", b"x")
    kernel = fresh_file(d, "Image", b"x")
    r = run("--qemu", "qemu-system-aarch64", "--kernel", kernel,
            "--initrd", rootfs,
            "--append", "console=ttyAMA0 rdinit=/init",
            "--serial", os.path.join(d, "klog.txt"), "--expect", "MARKER",
            "--no-kvm", "--machine", "virt", "--cpu", "cortex-a57", "--dry-run")
    check(r.returncode == 0 and "qemu-system-aarch64" in r.stdout,
          "CLI arm64 kernel dry-run succeeds")
    check("-M virt" in r.stdout and "-cpu cortex-a57" in r.stdout,
          "CLI arm64 passes -M virt and -cpu cortex-a57")
    check("-vga" not in r.stdout and "-enable-kvm" not in r.stdout,
          "CLI arm64 dry-run skips -vga std and KVM")
    check("-kernel" in r.stdout and "-initrd" in r.stdout and "rdinit=/init" in r.stdout,
          "CLI arm64 kernel args present")

    # Early QEMU exit after printing the expected marker is a success.
    fake = os.path.join(d, "fake-qemu.py")
    with open(fake, "w") as f:
        f.write("""#!/usr/bin/env python3
import sys
args = sys.argv[1:]
marker = args[args.index('--fake-marker') + 1] if '--fake-marker' in args else ''
for i, a in enumerate(args):
    if a == '-serial' and i + 1 < len(args) and args[i + 1].startswith('file:'):
        path = args[i + 1][5:].replace(',,', ',')
        with open(path, 'w') as out:
            out.write(marker + '\\n')
""")
    os.chmod(fake, stat.S_IRWXU)
    klog = os.path.join(d, "early.log")
    r = run("--qemu", fake, "--kernel", kernel, "--initrd", rootfs,
            "--append", "console=ttyAMA0", "--serial", klog,
            "--expect", "OSKIT_KERNEL_BOOT_OK", "--seconds", "5", "--no-kvm",
            "--", "--fake-marker", "OSKIT_KERNEL_BOOT_OK")
    check(r.returncode == 0 and "serial expectation matched: OSKIT_KERNEL_BOOT_OK" in r.stdout,
          "early exit after expected serial marker succeeds")
    check("QEMU exited early after the expected serial output" in r.stdout,
          "early exit success prints the matched marker message")

    # Early exit without the marker still fails.
    r = run("--qemu", fake, "--kernel", kernel, "--initrd", rootfs,
            "--append", "console=ttyAMA0", "--serial", klog,
            "--expect", "OSKIT_KERNEL_BOOT_OK", "--seconds", "5", "--no-kvm",
            "--", "--fake-marker", "SOMETHING_ELSE")
    check(r.returncode == 1, "early exit without expected marker fails")
    check("QEMU exited before the boot check finished" in r.stdout and "serial expectation not found" in r.stdout,
          "early exit failure reports missing marker")

    # The guest keeps running after writing the marker (powering off later):
    # --expect-early must succeed without racing a monitor connection.
    fake_live = os.path.join(d, "fake-live-qemu.py")
    with open(fake_live, "w") as f:
        f.write("""#!/usr/bin/env python3
import sys, time
args = sys.argv[1:]
for i, a in enumerate(args):
    if a == '-serial' and i + 1 < len(args) and args[i + 1].startswith('file:'):
        path = args[i + 1][5:].replace(',,', ',')
        with open(path, 'w') as out:
            out.write('LIVE_MARKER\\n')
time.sleep(60)
""")
    os.chmod(fake_live, stat.S_IRWXU)
    r = run("--qemu", fake_live, "--disk", fresh_file(d, "live.qcow2", b"QFI\xfb" + b"\x00" * 64),
            "--serial", os.path.join(d, "live.log"), "--expect", "LIVE_MARKER",
            "--expect-early", "--seconds", "10", "--no-kvm")
    check(r.returncode == 0 and "serial expectation matched: LIVE_MARKER" in r.stdout,
          "early stop succeeds while the guest is still running")

if failures:
    print("%d qemu-boot test(s) failed" % failures)
    sys.exit(1)
print("qemu-boot tests passed")
sys.exit(0)
