#!/usr/bin/env python3
"""Boot an installer ISO, run an unattended install to a qcow2 disk, then boot
the disk and wait for a login marker.

  qemu-install.py --iso halcora-full.iso --disk installed.qcow2 \
      --install-append "archisobasedir=halcora archisodevice=/dev/sr0 halcora.autoinstall=1 console=ttyS0" \
      --install-expect HALCORA_INSTALL_OK \
      --login-expect HALCORA_INSTALLED_LOGIN_READY \
      --log-dir proof/full

This is the unattended-install layer on top of `qemu-boot.py`. It works in two
phases:

1. Install phase. The kernel and initrd are read straight out of the ISO (no
   bootloader key timing), QEMU attaches the ISO as a CD drive together with
   the target qcow2 disk and boots that kernel with `--install-append` so the
   ISO's unattended install hook runs. The serial log must match
   `--install-expect`; if `--install-fail-expect` is given, matching that regex
   also stops the phase early so an installer failure fails fast. QEMU may exit
   after poweroff, or `qemu-boot.py --expect-early` stops the run as soon as a
   marker appears.
2. Installed-disk phase. QEMU boots only the qcow2 disk. The serial log must
   match `--login-expect`; `--expect-early` stops as soon as the installed
   system reaches login.

Outputs in `--log-dir`: `install.log` (installer serial), `install-run.log`
(qemu-boot output), `installed.log` (installed boot serial), `installed-run.log`
(qemu-boot output), and optional `install.png` / `installed.png`.

The ISO's kernel path defaults to `<top>/boot/x86_64/vmlinuz-linux` and the
initrd to `<top>/boot/x86_64/initramfs-linux.img`, where `<top>` is found by
looking for the usual archiso install directory (`halcora`, `arch`, ...). Use
`--iso-kernel` and `--iso-initrd` for other layouts.

Exit code 0 only when the install marker and the login marker both matched and
QEMU exited cleanly. Logs and the disk are kept on failure for inspection.
"""

import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
QEMU_BOOT = os.path.join(HERE, "qemu-boot.py")
ISO_CHECK = os.path.join(HERE, "iso-check.py")

KERNEL_CANDIDATES = (
    "{top}/boot/x86_64/vmlinuz-linux",
    "{top}/boot/x86_64/vmlinuz-linux-lts",
)
INITRD_CANDIDATES = (
    "{top}/boot/x86_64/initramfs-linux.img",
    "{top}/boot/x86_64/initramfs-linux-lts.img",
)
COMMON_TOPS = ("halcora", "arch")


def load_iso_check():
    spec = importlib.util.spec_from_file_location("oskit_iso_check", ISO_CHECK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def qemu_file_arg(path):
    """Escape a path for a QEMU file: option (commas separate options)."""
    return os.path.abspath(path).replace(",", ",,")


def normalize_iso_path(path):
    parts = [p for p in path.replace("\\", "/").split("/") if p and p != "."]
    if not parts:
        raise ValueError("ISO path is empty")
    return "/".join(parts)


def iso_entry(iso, path, ic=None, info=None):
    """Return the ISO directory entry for path, or None when it is missing."""
    ic = ic or load_iso_check()
    info = info or ic.inspect_iso(iso)
    path = normalize_iso_path(path)
    with open(iso, "rb") as f:
        entry = ic._find_path(f, info["root_lba"], info["root_size"],
                              info["block_size"], path)
    return entry


def iso_has_file(iso, path, ic=None, info=None):
    entry = iso_entry(iso, path, ic=ic, info=info)
    return entry is not None and not entry["is_dir"]


def extract_iso_file(iso, path, dest, ic=None, info=None):
    """Write one file from the ISO to dest. Returns dest or raises ValueError."""
    ic = ic or load_iso_check()
    info = info or ic.inspect_iso(iso)
    path = normalize_iso_path(path)
    entry = iso_entry(iso, path, ic=ic, info=info)
    if entry is None:
        raise ValueError("file not found in ISO: %s" % path)
    if entry["is_dir"]:
        raise ValueError("path in ISO is a directory, not a file: %s" % path)
    if entry["size"] <= 0:
        raise ValueError("file in ISO is empty: %s" % path)
    offset = entry["lba"] * info["block_size"]
    with open(iso, "rb") as src:
        src.seek(offset)
        data = src.read(entry["size"])
    if len(data) != entry["size"]:
        raise ValueError("short read from ISO for %s (%d of %d bytes)" %
                         (path, len(data), entry["size"]))
    parent = os.path.dirname(os.path.abspath(dest))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(dest, "wb") as out:
        out.write(data)
    return dest


def find_iso_boot_files(iso, kernel_path=None, initrd_path=None):
    """Locate the kernel and initrd inside the ISO.

    Returns (kernel_path, initrd_path, info). Raises ValueError with the
    top-level names when a layout cannot be found.
    """
    ic = load_iso_check()
    try:
        info = ic.inspect_iso(iso)
    except Exception as e:
        raise ValueError("cannot read ISO: %s" % e)
    tops = []
    for name in info.get("top_level", []):
        if name.endswith("/"):
            tops.append(name[:-1])
    ordered = list(COMMON_TOPS) + [t for t in tops if t not in COMMON_TOPS]
    if kernel_path:
        if not iso_has_file(iso, kernel_path, ic=ic, info=info):
            raise ValueError("ISO kernel not found: %s" % kernel_path)
    else:
        kernel_path = None
        for top in ordered:
            for cand in KERNEL_CANDIDATES:
                p = cand.format(top=top)
                if iso_has_file(iso, p, ic=ic, info=info):
                    kernel_path = p
                    break
            if kernel_path:
                break
        if not kernel_path:
            raise ValueError(
                "ISO kernel not found; looked under %s; top-level names: %s" %
                (", ".join(COMMON_TOPS), ", ".join(info.get("top_level", [])) or "(none)"))
    if initrd_path:
        if not iso_has_file(iso, initrd_path, ic=ic, info=info):
            raise ValueError("ISO initrd not found: %s" % initrd_path)
    else:
        # Prefer the sibling initrd next to the kernel (or the same top dir).
        kparts = normalize_iso_path(kernel_path).split("/")
        top = kparts[0] if len(kparts) > 1 else ""
        candidates = []
        if top:
            candidates += [c.format(top=top) for c in INITRD_CANDIDATES]
        candidates += [c.format(top=t) for t in ordered for c in INITRD_CANDIDATES]
        seen = set()
        initrd_path = None
        for p in candidates:
            if p in seen:
                continue
            seen.add(p)
            if iso_has_file(iso, p, ic=ic, info=info):
                initrd_path = p
                break
        if not initrd_path:
            raise ValueError(
                "ISO initrd not found next to %s; pass --iso-initrd" % kernel_path)
    return normalize_iso_path(kernel_path), normalize_iso_path(initrd_path), info


def validate_args(a, ap):
    if a.seconds <= 0 or a.login_seconds <= 0:
        ap.error("--seconds and --login-seconds must be positive")
    if a.mem <= 0 or a.cpus <= 0:
        ap.error("--mem and --cpus must be positive")
    patterns = [("--install-expect", a.install_expect),
                ("--login-expect", a.login_expect)]
    if getattr(a, "install_fail_expect", None):
        patterns.append(("--install-fail-expect", a.install_fail_expect))
    for label, pattern in patterns:
        try:
            re.compile(pattern)
        except re.error as e:
            ap.error("bad %s pattern: %s" % (label, e))
    if a.disk and os.path.exists(a.disk) and not a.force and not a.dry_run:
        ap.error("disk already exists (use --force to replace): %s" % a.disk)
    if not os.path.isfile(a.iso):
        ap.error("ISO file not found: %s" % a.iso)


def build_install_cmd(a, kernel_file, initrd_file):
    """Command for qemu-boot.py that boots the ISO kernel with the install cmdline."""
    expect = a.install_expect
    fail_expect = getattr(a, "install_fail_expect", None)
    if fail_expect:
        expect = "(?:%s)|(?:%s)" % (a.install_expect, fail_expect)
    cmd = [
        sys.executable, QEMU_BOOT,
        "--qemu", a.qemu,
        "--kernel", kernel_file,
        "--initrd", initrd_file,
        "--append", a.install_append,
        "--serial", os.path.join(a.log_dir, "install.log"),
        "--expect", expect,
        "--expect-early",
        "--mem", str(a.mem),
        "--cpus", str(a.cpus),
        "--seconds", str(a.seconds),
    ]
    if a.no_kvm:
        cmd += ["--no-kvm"]
    cmd += [
        "--",
        "-cdrom", os.path.abspath(a.iso),
        "-drive", "file=" + qemu_file_arg(a.disk) + ",format=qcow2,if=" + a.disk_if,
    ]
    return cmd


def build_disk_cmd(a):
    """Command for qemu-boot.py that boots only the installed qcow2 disk."""
    cmd = [
        sys.executable, QEMU_BOOT,
        "--qemu", a.qemu,
        "--disk", os.path.abspath(a.disk),
        "--disk-if", a.disk_if,
        "--disk-format", "qcow2",
        "--serial", os.path.join(a.log_dir, "installed.log"),
        "--expect", a.login_expect,
        "--expect-early",
        "--mem", str(a.mem),
        "--cpus", str(a.cpus),
        "--seconds", str(a.login_seconds),
    ]
    if a.no_kvm:
        cmd += ["--no-kvm"]
    if a.login_shot:
        cmd += ["--shot", a.login_shot]
    if a.uefi:
        cmd += ["--uefi"]
        if a.ovmf:
            cmd += ["--ovmf", a.ovmf]
        if a.ovmf_vars:
            cmd += ["--ovmf-vars", a.ovmf_vars]
    return cmd


def run_phase(cmd, run_log):
    os.makedirs(os.path.dirname(os.path.abspath(run_log)) or ".", exist_ok=True)
    with open(run_log, "w", encoding="utf-8") as f:
        f.write("+ " + " ".join(cmd) + "\n")
        f.flush()
        proc = subprocess.run(cmd, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        f.write(proc.stdout or "")
    return proc.returncode


def create_disk(a, ap):
    qemu_img = a.qemu_img or "qemu-img"
    if shutil.which(qemu_img) is None and not os.path.isfile(qemu_img):
        ap.error("qemu-img not found: " + qemu_img)
    if os.path.exists(a.disk):
        if not a.force:
            ap.error("disk already exists (use --force to replace): " + a.disk)
        os.remove(a.disk)
    parent = os.path.dirname(os.path.abspath(a.disk))
    if parent:
        os.makedirs(parent, exist_ok=True)
    cmd = [qemu_img, "create", "-f", "qcow2", a.disk, a.disk_size]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        print("qemu-img failed: %s" % (proc.stderr or proc.stdout).strip())
        return False
    if not os.path.isfile(a.disk) or os.path.getsize(a.disk) == 0:
        print("qemu-img did not create a disk: %s" % a.disk)
        return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso", required=True, help="installer ISO to boot")
    ap.add_argument("--disk", required=True, help="qcow2 disk to create and install to")
    ap.add_argument("--disk-size", default="20G", help="size passed to qemu-img create (default 20G)")
    ap.add_argument("--disk-if", default="virtio", choices=["virtio", "ide", "scsi", "usb"],
                    help="disk bus for the installed disk (default virtio)")
    ap.add_argument("--iso-kernel", help="kernel path inside the ISO (default: auto-detect)")
    ap.add_argument("--iso-initrd", help="initrd path inside the ISO (default: auto-detect)")
    ap.add_argument("--install-append", default="console=ttyS0",
                    help="kernel command line for the installer boot")
    ap.add_argument("--install-expect", required=True,
                    help="regex the installer serial log must match")
    ap.add_argument("--install-fail-expect",
                    help="optional regex for installer failure; stops the install phase early and fails")
    ap.add_argument("--login-expect", default="login:",
                    help="regex the installed-system serial log must match for login")
    ap.add_argument("--log-dir", default="qemu-install-proof", help="directory for logs and screenshots")
    ap.add_argument("--login-shot", help="optional installed-login screenshot path")
    ap.add_argument("--seconds", type=int, default=1800,
                    help="maximum seconds for the install phase (default 1800)")
    ap.add_argument("--login-seconds", type=int, default=300,
                    help="maximum seconds to wait for the installed login marker (default 300)")
    ap.add_argument("--mem", type=int, default=4096, help="RAM in MB (default 4096)")
    ap.add_argument("--cpus", type=int, default=2, help="CPU count (default 2)")
    ap.add_argument("--no-kvm", action="store_true", help="do not use KVM")
    ap.add_argument("--uefi", action="store_true", help="boot the installed disk with OVMF")
    ap.add_argument("--ovmf", help="OVMF CODE firmware file")
    ap.add_argument("--ovmf-vars", help="OVMF VARS file")
    ap.add_argument("--qemu", default="qemu-system-x86_64", help="QEMU binary")
    ap.add_argument("--qemu-img", help="qemu-img binary (default qemu-img)")
    ap.add_argument("--force", action="store_true", help="replace an existing qcow2 disk")
    ap.add_argument("--keep-kernel", action="store_true",
                    help="keep extracted kernel/initrd in the log directory")
    ap.add_argument("--dry-run", action="store_true",
                    help="check ISO/arguments and print both commands without running them")
    a = ap.parse_args()

    validate_args(a, ap)
    os.makedirs(a.log_dir, exist_ok=True)
    try:
        kernel_path, initrd_path, iso_info = find_iso_boot_files(
            a.iso, a.iso_kernel, a.iso_initrd)
    except ValueError as e:
        print("qemu-install: %s" % e, file=sys.stderr)
        return 2

    tmp = tempfile.mkdtemp(prefix="qemu-install-")
    kernel_file = os.path.join(a.log_dir, "kernel") if a.keep_kernel else os.path.join(tmp, "vmlinuz")
    initrd_file = os.path.join(a.log_dir, "initrd") if a.keep_kernel else os.path.join(tmp, "initramfs.img")
    ok = False
    try:
        extract_iso_file(a.iso, kernel_path, kernel_file)
        extract_iso_file(a.iso, initrd_path, initrd_file)
        install_cmd = build_install_cmd(a, kernel_file, initrd_file)
        disk_cmd = build_disk_cmd(a)

        print("ISO: %s (label %s)" % (a.iso, iso_info.get("label", "")))
        print("kernel in ISO: %s" % kernel_path)
        print("initrd in ISO: %s" % initrd_path)
        print("+ " + " ".join(install_cmd))
        print("+ " + " ".join(disk_cmd))
        if a.dry_run:
            return 0

        if shutil.which(a.qemu) is None and not os.path.isfile(a.qemu):
            print("qemu-install: QEMU not found: %s" % a.qemu, file=sys.stderr)
            return 1

        if not create_disk(a, ap):
            return 1

        print("==> phase 1: boot ISO kernel, unattended install")
        install_log = os.path.join(a.log_dir, "install.log")
        rc = run_phase(install_cmd, os.path.join(a.log_dir, "install-run.log"))
        if rc != 0:
            print("INSTALL PHASE FAILED (qemu-boot exit %d); see %s" %
                  (rc, os.path.join(a.log_dir, "install-run.log")))
            print_log_tail(install_log)
            return 1
        if not iso_install_marker(a, install_log):
            fail_expect = getattr(a, "install_fail_expect", None)
            if fail_expect and log_matches(install_log, fail_expect):
                print("INSTALL PHASE FAILED: installer reported failure marker: %s" % fail_expect)
            else:
                print("INSTALL PHASE FAILED: marker not found: %s" % a.install_expect)
            print_log_tail(install_log)
            return 1
        print("install marker matched: %s" % a.install_expect)

        print("==> phase 2: boot installed disk, wait for login")
        rc = run_phase(disk_cmd, os.path.join(a.log_dir, "installed-run.log"))
        if rc != 0:
            print("INSTALLED BOOT PHASE FAILED (qemu-boot exit %d); see %s" %
                  (rc, os.path.join(a.log_dir, "installed-run.log")))
            print_log_tail(os.path.join(a.log_dir, "installed.log"))
            return 1
        ok = True
        print("installed login marker matched: %s" % a.login_expect)
        print("qemu-install proof passed: %s" % a.disk)
        return 0
    finally:
        if not a.keep_kernel:
            shutil.rmtree(tmp, ignore_errors=True)
        if not ok and not a.dry_run:
            print("logs kept in %s" % a.log_dir)


def log_matches(log_path, pattern):
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return False
    return re.search(pattern, text) is not None


def iso_install_marker(a, log_path):
    return log_matches(log_path, a.install_expect)


def print_log_tail(log_path, lines=30):
    """Print the end of a serial log on failure so CI shows the cause."""
    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        print("(no serial log: %s)" % log_path)
        return
    tail = text.splitlines()[-lines:]
    if tail:
        print("--- %s (last %d lines) ---" % (log_path, len(tail)))
        print("\n".join(tail))
        print("--- end log ---")


if __name__ == "__main__":
    sys.exit(main())
