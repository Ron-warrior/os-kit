#!/usr/bin/env python3
"""Tests for qemu-install.py that need no QEMU or qemu-img.

Uses the tiny generated ISO, a fake qemu-img, and a fake QEMU that writes the
requested serial markers. Covers ISO file extraction, boot-file discovery,
command building, dry-run, a complete install + disk-login run, marker failure,
existing-disk refusal, and CLI validation.
"""

import importlib.util
import os
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "bin", "qemu-install.py")
spec = importlib.util.spec_from_file_location("qemu_install", SCRIPT)
qi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qi)

failures = 0


def check(cond, label):
    global failures
    if not cond:
        failures += 1
        print("FAIL:", label)
    else:
        print("ok:", label)


def write_exec(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, stat.S_IRWXU)
    return path


def make_iso(tmp):
    iso = os.path.join(tmp, "test.iso")
    subprocess.run([sys.executable, os.path.join(HERE, "make_test_iso.py"), iso],
                   check=True, capture_output=True)
    return iso


FAKE_QEMU_IMG = r"""#!/usr/bin/env python3
import sys
args = sys.argv[1:]
# qemu-img create -f qcow2 DISK SIZE
if len(args) < 4 or args[0] != "create":
    print("unexpected qemu-img args: %r" % (args,), file=sys.stderr)
    sys.exit(2)
disk = args[3]
with open(disk, "wb") as f:
    f.write(b"QFI\xfb" + b"\x00" * 65536)
print("Formatting '%s', fmt=qcow2" % disk)
"""

FAKE_QEMU = r"""#!/usr/bin/env python3
import os, sys
args = sys.argv[1:]
args_dump = os.environ.get("FAKE_QEMU_ARGS")
if args_dump:
    with open(args_dump, "a") as f:
        f.write(" ".join(args) + "\n")
serial = None
for i, a in enumerate(args):
    if a == "-serial" and i + 1 < len(args) and args[i + 1].startswith("file:"):
        serial = args[i + 1][5:].replace(",,", ",")
if serial is None:
    sys.exit(2)
if "-kernel" in args:
    marker = os.environ.get("FAKE_INSTALL_MARKER", "INSTALL_OK")
else:
    marker = os.environ.get("FAKE_LOGIN_MARKER", "LOGIN_READY")
with open(serial, "a") as f:
    f.write(marker + "\n")
if os.environ.get("FAKE_QEMU_EXIT"):
    sys.exit(int(os.environ["FAKE_QEMU_EXIT"]))
"""


def run_cli(*args, env=None):
    e = dict(os.environ)
    if env:
        e.update(env)
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True,
                          text=True, env=e)


with tempfile.TemporaryDirectory() as d:
    iso = make_iso(d)

    # --- ISO extraction and discovery -------------------------------------
    kpath, ipath, info = qi.find_iso_boot_files(iso, "HELLO.TXT", "HELLO.TXT")
    check(kpath == "HELLO.TXT" and ipath == "HELLO.TXT", "explicit ISO kernel/initrd paths accepted")
    check(info["label"] == "OSKIT_TEST", "ISO metadata read")
    out = os.path.join(d, "extracted.bin")
    qi.extract_iso_file(iso, "HELLO.TXT", out)
    check(open(out, "rb").read() == b"hello\n", "extract_iso_file reads exact file bytes")
    check(qi.iso_has_file(iso, "HELLO.TXT"), "iso_has_file finds a file")
    check(not qi.iso_has_file(iso, "NOPE.TXT"), "iso_has_file rejects a missing file")
    try:
        qi.extract_iso_file(iso, "NOPE.TXT", out)
        check(False, "extract_iso_file rejects a missing file")
    except ValueError:
        check(True, "extract_iso_file rejects a missing file")
    try:
        qi.find_iso_boot_files(iso)
        check(False, "auto-discovery reports missing archiso layout")
    except ValueError as e:
        check("HELLO.TXT" in str(e), "auto-discovery error names the top-level contents")

    # --- command building --------------------------------------------------
    class A:
        qemu = "qemu-system-x86_64"
        iso = iso
        disk = os.path.join(d, "disk.qcow2")
        disk_if = "virtio"
        log_dir = os.path.join(d, "logs")
        install_append = "halcora.autoinstall=1 console=ttyS0"
        install_expect = "INSTALL_OK"
        install_fail_expect = None
        login_expect = "LOGIN_READY"
        seconds = 60
        login_seconds = 60
        mem = 1024
        cpus = 2
        no_kvm = True
        uefi = False
        ovmf = None
        ovmf_vars = None
        login_shot = None

    a = A()
    os.makedirs(a.log_dir, exist_ok=True)
    icmd = qi.build_install_cmd(a, "/tmp/k", "/tmp/i")
    check("--kernel" in icmd and "/tmp/k" in icmd and "--initrd" in icmd, "install command passes kernel/initrd")
    check("--append" in icmd and a.install_append in icmd, "install command passes append")
    check("-cdrom" in icmd and iso in icmd, "install command attaches ISO")
    check("-drive" in icmd and
          any(x.startswith("file=" + os.path.abspath(a.disk)) and "format=qcow2" in x and "if=virtio" in x
              for x in icmd),
          "install command attaches the target qcow2 disk as virtio")
    check(qi.qemu_file_arg("/tmp/a,b.qcow2") == "/tmp/a,,b.qcow2", "qemu file path escapes commas")
    check("--expect-early" in icmd and "INSTALL_OK" in icmd, "install command uses expect-early")
    a.install_fail_expect = "INSTALL_FAILED"
    icmd_fail = qi.build_install_cmd(a, "/tmp/k", "/tmp/i")
    expect_arg = icmd_fail[icmd_fail.index("--expect") + 1]
    check("INSTALL_OK" in expect_arg and "INSTALL_FAILED" in expect_arg,
          "install command combines success and failure markers")
    a.install_fail_expect = None
    check("--no-kvm" in icmd, "install command passes --no-kvm")
    dcmd = qi.build_disk_cmd(a)
    check("--disk" in dcmd and a.disk in dcmd and "--disk-format" in dcmd and "qcow2" in dcmd,
          "disk command boots qcow2 disk")
    check("--expect-early" in dcmd and "LOGIN_READY" in dcmd, "disk command waits for login marker")
    check("--cdrom" not in dcmd and "-cdrom" not in dcmd, "disk command has no installer ISO attached")
    a.uefi = True
    dcmd = qi.build_disk_cmd(a)
    check("--uefi" in dcmd, "disk command can pass UEFI")

    # --- dry-run -----------------------------------------------------------
    r = run_cli("--iso", iso, "--disk", os.path.join(d, "dry.qcow2"),
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "INSTALL_OK", "--login-expect", "LOGIN_READY",
                "--log-dir", os.path.join(d, "drylogs"), "--dry-run")
    check(r.returncode == 0, "dry-run exits 0")
    check("kernel in ISO: HELLO.TXT" in r.stdout and "-cdrom" in r.stdout,
          "dry-run prints extracted boot files and install command")
    check(not os.path.exists(os.path.join(d, "dry.qcow2")), "dry-run does not create a disk")

    # --- CLI validation ----------------------------------------------------
    r = run_cli("--iso", os.path.join(d, "missing.iso"), "--disk", os.path.join(d, "x.qcow2"),
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "X", "--dry-run")
    check(r.returncode == 2 and "ISO file not found" in r.stderr, "missing ISO exits 2")
    r = run_cli("--iso", iso, "--disk", os.path.join(d, "x.qcow2"),
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "[bad", "--dry-run")
    check(r.returncode == 2 and "bad --install-expect pattern" in r.stderr, "bad install regex exits 2")
    r = run_cli("--iso", iso, "--disk", os.path.join(d, "x.qcow2"),
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "X", "--login-expect", "[bad", "--dry-run")
    check(r.returncode == 2 and "bad --login-expect pattern" in r.stderr, "bad login regex exits 2")

    # --- full run with fake tools ------------------------------------------
    fake_qemu = write_exec(os.path.join(d, "fake-qemu.py"), FAKE_QEMU)
    fake_img = write_exec(os.path.join(d, "fake-qemu-img.py"), FAKE_QEMU_IMG)
    disk = os.path.join(d, "installed.qcow2")
    logs = os.path.join(d, "logs-run")
    args_log = os.path.join(d, "qemu-args.log")
    r = run_cli("--iso", iso, "--disk", disk,
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "INSTALL_OK", "--login-expect", "LOGIN_READY",
                "--log-dir", logs, "--qemu", fake_qemu, "--qemu-img", fake_img,
                "--seconds", "5", "--login-seconds", "5", "--no-kvm",
                env={"FAKE_QEMU_ARGS": args_log})
    check(r.returncode == 0, "full install + disk boot passes with fake QEMU")
    check("qemu-install proof passed" in r.stdout, "full run prints proof passed")
    check(os.path.isfile(disk) and open(disk, "rb").read(4) == b"QFI\xfb",
          "full run created a qcow2 disk")
    for name in ("install.log", "install-run.log", "installed.log", "installed-run.log"):
        p = os.path.join(logs, name)
        check(os.path.isfile(p) and os.path.getsize(p) > 0, "full run wrote %s" % name)
    check("INSTALL_OK" in open(os.path.join(logs, "install.log")).read(), "install log has install marker")
    check("LOGIN_READY" in open(os.path.join(logs, "installed.log")).read(), "installed log has login marker")
    check("+ " in open(os.path.join(logs, "install-run.log")).read(), "install-run log records the command")
    qemu_runs = [line for line in open(args_log).read().splitlines() if line]
    check(len(qemu_runs) == 2, "fake QEMU ran exactly the install and disk phases")
    check("-cdrom" in qemu_runs[0] and os.path.abspath(iso) in qemu_runs[0] and
          "-drive" in qemu_runs[0] and
          ("file=" + os.path.abspath(disk).replace(",", ",,")) in qemu_runs[0] and
          "format=qcow2" in qemu_runs[0] and "if=virtio" in qemu_runs[0],
          "install phase QEMU receives ISO and target disk")
    check("-cdrom" not in qemu_runs[1] and "-drive" in qemu_runs[1] and
          ("file=" + os.path.abspath(disk).replace(",", ",,") + ",format=qcow2,if=virtio") in qemu_runs[1],
          "disk phase QEMU boots the installed disk without the ISO")

    # Existing disk is refused without --force.
    r = run_cli("--iso", iso, "--disk", disk,
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "INSTALL_OK", "--log-dir", logs,
                "--qemu", fake_qemu, "--qemu-img", fake_img,
                "--seconds", "5", "--login-seconds", "5", "--no-kvm")
    check(r.returncode == 2 and "disk already exists" in r.stderr, "existing disk is refused")
    # --force replaces it.
    r = run_cli("--iso", iso, "--disk", disk,
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "INSTALL_OK", "--login-expect", "LOGIN_READY",
                "--log-dir", logs, "--qemu", fake_qemu, "--qemu-img", fake_img,
                "--seconds", "5", "--login-seconds", "5", "--no-kvm", "--force")
    check(r.returncode == 0, "--force replaces an existing disk")

    # Wrong login marker fails and keeps logs/disk.
    bad_logs = os.path.join(d, "logs-bad")
    bad_disk = os.path.join(d, "bad.qcow2")
    r = run_cli("--iso", iso, "--disk", bad_disk,
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "INSTALL_OK", "--login-expect", "NEVER_THERE",
                "--log-dir", bad_logs, "--qemu", fake_qemu, "--qemu-img", fake_img,
                "--seconds", "5", "--login-seconds", "5", "--no-kvm",
                env={"FAKE_LOGIN_MARKER": "WRONG"})
    check(r.returncode == 1, "wrong login marker fails")
    check("INSTALLED BOOT PHASE FAILED" in r.stdout, "failure names the installed boot phase")
    check(os.path.isfile(os.path.join(bad_logs, "installed-run.log")), "failure keeps installed-run.log")
    check(os.path.isfile(bad_disk), "failure keeps the disk for inspection")

    # Wrong install marker fails before disk boot.
    fail_logs = os.path.join(d, "logs-fail-install")
    r = run_cli("--iso", iso, "--disk", os.path.join(d, "fail.qcow2"),
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "INSTALL_OK", "--login-expect", "LOGIN_READY",
                "--log-dir", fail_logs, "--qemu", fake_qemu, "--qemu-img", fake_img,
                "--seconds", "5", "--login-seconds", "5", "--no-kvm",
                env={"FAKE_INSTALL_MARKER": "WRONG"})
    check(r.returncode == 1, "wrong install marker fails")
    check("INSTALL PHASE FAILED" in r.stdout, "failure names the install phase")
    check(not os.path.exists(os.path.join(fail_logs, "installed.log")),
          "failed install does not boot the disk")

    # Failure marker fails fast and names the failure instead of waiting.
    fast_logs = os.path.join(d, "logs-fail-fast")
    r = run_cli("--iso", iso, "--disk", os.path.join(d, "failfast.qcow2"),
                "--iso-kernel", "HELLO.TXT", "--iso-initrd", "HELLO.TXT",
                "--install-expect", "INSTALL_OK",
                "--install-fail-expect", "HALCORA_INSTALL_FAILED",
                "--login-expect", "LOGIN_READY",
                "--log-dir", fast_logs, "--qemu", fake_qemu, "--qemu-img", fake_img,
                "--seconds", "5", "--login-seconds", "5", "--no-kvm",
                env={"FAKE_INSTALL_MARKER": "HALCORA_INSTALL_FAILED: rc=1"})
    check(r.returncode == 1, "install failure marker fails the run")
    check("installer reported failure marker" in r.stdout, "failure marker is reported clearly")
    check("HALCORA_INSTALL_FAILED" in open(os.path.join(fast_logs, "install.log")).read(),
          "failure marker is kept in the install log")
    check(not os.path.exists(os.path.join(fast_logs, "installed.log")),
          "failed install marker does not boot the disk")

if failures:
    print("%d qemu-install test(s) failed" % failures)
    sys.exit(1)
print("qemu-install tests passed")
sys.exit(0)
