#!/usr/bin/env python3
"""Boot an ISO, a disk or a kernel in QEMU headless, save the log and screenshots.

One harness for the OS projects (halcora and the Linux kernel repo):

  qemu-boot.py --iso halcora-full.iso --shot boot.png --serial boot.log
  qemu-boot.py --disk installed.qcow2 --uefi --shot desktop.png
  qemu-boot.py --kernel arch/x86/boot/bzImage --initrd initrd.img --append "console=ttyS0" --serial klog.txt
  qemu-boot.py --qemu qemu-system-aarch64 --machine virt --cpu cortex-a57 --no-kvm \
      --kernel arch/arm64/boot/Image --initrd initramfs.cpio.gz \
      --append "console=ttyAMA0 rdinit=/init" --serial klog.txt --expect BOOT_OK
  qemu-boot.py --iso halcora.iso --actions steps.txt
  qemu-boot.py --disk installed.qcow2 --serial boot.log --expect "login:" --expect-early --seconds 300

An actions file drives a longer run, one step per line:

  wait 20                     wait that many seconds
  shot shots/01-first.png     save a PNG screenshot now
  key ret                     send one QEMU key name (ret, spc, esc, a, shift-a)
  type hello world            type text through the keyboard
  hmp info status             send one raw QEMU monitor command
  note looked right           print a note into the run output

It starts QEMU with no window, waits, takes the screenshots, then quits QEMU
and prints what it got. `--expect-early` stops the wait as soon as `--expect`
matches the serial log instead of waiting the full `--seconds`; the normal
screenshot, actions and expect checks still run while QEMU is running. Exit
code 1 when QEMU failed to start, exited early without a matching --expect, a
screenshot could not be written, or a serial log did not match --expect.

Use --dry-run to print the QEMU command line without starting QEMU.
"""

import argparse
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time

OVMF_CODE_PATHS = [
    "/usr/share/edk2/x64/OVMF_CODE.4m.fd",
    "/usr/share/edk2/x64/OVMF_CODE.fd",
    "/usr/share/edk2/ovmf/OVMF_CODE.fd",
    "/usr/share/OVMF/OVMF_CODE_4M.fd",
    "/usr/share/OVMF/OVMF_CODE.fd",
    "/usr/share/qemu/OVMF.fd",
]
OVMF_VARS_PATHS = [
    "/usr/share/edk2/x64/OVMF_VARS.4m.fd",
    "/usr/share/edk2/x64/OVMF_VARS.fd",
    "/usr/share/edk2/ovmf/OVMF_VARS.fd",
    "/usr/share/OVMF/OVMF_VARS_4M.fd",
    "/usr/share/OVMF/OVMF_VARS.fd",
]

# QEMU sendkey names for the characters we are likely to type.
KEYS = {
    " ": "spc", "-": "minus", "=": "equal", ".": "dot", ",": "comma",
    "/": "slash", ";": "semicolon", "'": "apostrophe", "[": "bracket_left",
    "]": "bracket_right", "\\": "backslash", "`": "grave_accent",
    "\n": "ret", "\t": "tab",
}
SHIFTED = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6",
    "&": "7", "*": "8", "(": "9", ")": "0", "_": "minus", "+": "equal",
    ":": "semicolon", '"': "apostrophe", "<": "comma", ">": "dot",
    "?": "slash", "|": "backslash", "~": "grave_accent", "{": "bracket_left",
    "}": "bracket_right",
}
ACTION_VERBS = ("wait", "shot", "key", "type", "hmp", "note")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def first_existing(paths):
    for p in paths:
        if os.path.isfile(p):
            return p
    return None


def sibling_vars(code_path):
    """Find the OVMF VARS file that sits next to a CODE fd."""
    d = os.path.dirname(os.path.abspath(code_path))
    name = os.path.basename(code_path)
    for cand in (name.replace("CODE", "VARS"), name.replace("_CODE", "_VARS")):
        p = os.path.join(d, cand)
        if os.path.isfile(p) and cand != name:
            return p
    return None


def qemu_file_arg(path):
    """Escape a path for a QEMU file: option (commas separate options)."""
    return os.path.abspath(path).replace(",", ",,")


def disk_format(path, requested="auto"):
    """Sniff qcow2 by its magic; everything else is treated as raw."""
    if requested in ("raw", "qcow2"):
        return requested
    try:
        with open(path, "rb") as f:
            magic = f.read(4)
    except OSError:
        return "raw"
    return "qcow2" if magic == b"QFI\xfb" else "raw"


def hmp_quote(path):
    """Quote a filename for the QEMU monitor."""
    text = os.path.abspath(path).replace("\\", "\\\\").replace('"', '\\"')
    return '"' + text + '"'


def parse_actions(path):
    """Read an actions file into (line_number, verb, rest) tuples.

    Raises ValueError with a clear message on an unknown verb or bad wait.
    """
    out = []
    with open(path, "r", encoding="utf-8") as f:
        for n, raw in enumerate(f, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            verb, _, rest = line.partition(" ")
            verb = verb.lower()
            rest = rest.strip()
            if verb not in ACTION_VERBS:
                raise ValueError("line %d: unknown action: %s" % (n, line))
            if verb == "wait":
                try:
                    seconds = float(rest or "5")
                except ValueError:
                    raise ValueError("line %d: wait needs a number of seconds" % n)
                if seconds < 0:
                    raise ValueError("line %d: wait cannot be negative" % n)
            elif verb == "shot" and not rest:
                raise ValueError("line %d: shot needs a path" % n)
            out.append((n, verb, rest))
    return out


class Monitor:
    """One connection to the QEMU monitor socket."""

    def __init__(self, sock_path, connect_timeout=20.0):
        deadline = time.time() + connect_timeout
        self.sock = None
        while True:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(1.0)
            try:
                s.connect(sock_path)
                self.sock = s
                break
            except OSError:
                s.close()
                if time.time() > deadline:
                    raise
                time.sleep(0.25)
        self._drain(0.5)

    def _drain(self, seconds=0.3):
        end = time.time() + seconds
        out = b""
        while time.time() < end:
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            out += chunk
            end = time.time() + 0.1
        return out

    def cmd(self, command, timeout=10.0):
        """Send one command and return its reply, stopping at the (qemu) prompt."""
        self._drain(0.1)
        self.sock.sendall(command.encode() + b"\n")
        out = b""
        end = time.time() + timeout
        while time.time() < end:
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            out += chunk
            # The prompt comes back at the end of the reply, not in the banner.
            if out.rstrip().endswith(b"(qemu)"):
                break
        return clean_reply(out.decode("utf-8", "replace"), command)

    def close(self):
        try:
            if self.sock is not None:
                self.sock.close()
        except OSError:
            pass


def clean_reply(text, command=""):
    """Remove QEMU monitor line-editing escapes and the echoed command line.

    QEMU redraws the echoed command with carriage returns (i, in, inf, ...),
    so keep only the last redraw on each line before dropping the echo.
    """
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    lines = []
    for raw in text.split("\n"):
        if raw.endswith("\r"):
            raw = raw[:-1]
        if "\r" in raw:
            raw = raw.split("\r")[-1]
        lines.append(raw)
    if command:
        want = command.strip()
        # QEMU echoes the command with readline redraws; after stripping escape
        # codes the echo repeats prefixes but still ends with the full command.
        while lines and lines[0].strip().endswith(want):
            lines = lines[1:]
    reply = "\n".join(lines).strip()
    if reply.endswith("(qemu)"):
        reply = reply[:-len("(qemu)")].rstrip()
    return reply + ("\n" if reply else "")


def png_ok(path):
    try:
        if os.path.getsize(path) < len(PNG_MAGIC) + 8:
            return False
        with open(path, "rb") as f:
            return f.read(len(PNG_MAGIC)) == PNG_MAGIC
    except OSError:
        return False


def screendump(mon, path, wait=15.0):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    reply = mon.cmd("screendump " + hmp_quote(path) + " -f png")
    deadline = time.time() + wait
    while time.time() < deadline:
        if os.path.exists(path) and png_ok(path):
            return True, reply
        time.sleep(0.25)
    return False, reply


def send_key(mon, key, hold_ms=50):
    mon.cmd("sendkey " + key + " " + str(hold_ms))


def send_text(mon, text):
    for ch in text:
        if ch in KEYS:
            name = KEYS[ch]
        elif ch.isdigit() or (ch.isalpha() and ch.islower()):
            name = ch
        elif ch in SHIFTED:
            name = "shift-" + SHIFTED[ch]
        elif ch.isalpha():
            name = "shift-" + ch.lower()
        else:
            continue
        send_key(mon, name, 30)


def run_actions(mon, actions_path, results):
    """Run an actions file. Returns False if any step failed."""
    try:
        actions = parse_actions(actions_path)
    except (OSError, ValueError) as e:
        print("actions file error: %s" % e)
        return False
    good = True
    for n, verb, rest in actions:
        try:
            if verb == "wait":
                time.sleep(float(rest or 5))
            elif verb == "shot":
                ok, _ = screendump(mon, rest)
                print(("screenshot: " if ok else "MISSING screenshot: ") + rest)
                results.append((rest, ok))
                if not ok:
                    good = False
            elif verb == "key":
                send_key(mon, rest or "ret")
            elif verb == "type":
                send_text(mon, rest)
            elif verb == "hmp":
                print("hmp> " + rest)
                print(mon.cmd(rest).strip())
            elif verb == "note":
                print("note: " + rest)
        except (OSError, ValueError) as e:
            print("action failed on line %d (%s): %s" % (n, verb, e))
            good = False
    return good


def is_arm_qemu(qemu):
    """True for arm/aarch64 QEMU binaries, where x86 -vga std is wrong."""
    name = os.path.basename(qemu).lower()
    return "aarch64" in name or "arm" in name


def kvm_usable(path="/dev/kvm"):
    """True when the KVM device exists and this user can read and write it."""
    return os.path.exists(path) and os.access(path, os.R_OK | os.W_OK)


def build_command(a, tmpdir):
    """Build the QEMU argument list from parsed options (no QEMU start)."""
    cmd = [
        a.qemu, "-m", str(a.mem), "-smp", str(a.cpus),
        "-display", "none",
    ]
    vga = getattr(a, "vga", "auto") or "auto"
    if vga == "auto":
        if not is_arm_qemu(a.qemu):
            cmd += ["-vga", "std"]
    elif vga != "none":
        cmd += ["-vga", vga]
    cmd += ["-no-reboot"]
    if getattr(a, "machine", None):
        cmd += ["-M", a.machine]
    if not a.no_kvm and kvm_usable():
        cmd += ["-enable-kvm"]
        if not getattr(a, "cpu", None):
            cmd += ["-cpu", "host"]
    if getattr(a, "cpu", None):
        cmd += ["-cpu", a.cpu]

    if a.iso:
        cmd += ["-cdrom", a.iso, "-boot", "d"]
    elif a.disk:
        fmt = disk_format(a.disk, getattr(a, "disk_format", "auto"))
        iface = getattr(a, "disk_if", "virtio")
        cmd += ["-drive", "file=" + qemu_file_arg(a.disk) + ",format=" + fmt + ",if=" + iface]
        cmd += ["-boot", "a" if iface == "floppy" else "c"]
    else:
        cmd += ["-kernel", a.kernel, "-append", a.append]
        if a.initrd:
            cmd += ["-initrd", a.initrd]

    if a.uefi or a.ovmf:
        code = a.ovmf or first_existing(OVMF_CODE_PATHS)
        if not code:
            raise ValueError("OVMF firmware not found; pass --ovmf FILE")
        vars_src = a.ovmf_vars
        if not vars_src and a.ovmf:
            vars_src = sibling_vars(a.ovmf)
        if not vars_src:
            vars_src = first_existing(OVMF_VARS_PATHS)
        if vars_src:
            vars_copy = os.path.join(tmpdir, "OVMF_VARS.fd")
            with open(vars_src, "rb") as src_f, open(vars_copy, "wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f)
            cmd += [
                "-drive", "if=pflash,format=raw,unit=0,readonly=on,file=" + qemu_file_arg(code),
                "-drive", "if=pflash,format=raw,unit=1,file=" + qemu_file_arg(vars_copy),
            ]
        else:
            cmd += ["-bios", code]

    if a.serial:
        cmd += ["-serial", "file:" + qemu_file_arg(a.serial)]
    else:
        cmd += ["-serial", "none"]
    cmd += ["-monitor", "unix:" + os.path.join(tmpdir, "monitor.sock") + ",server,nowait"]
    if a.qemu_args:
        extra = a.qemu_args[1:] if a.qemu_args[0] == "--" else a.qemu_args
        cmd += [x for x in extra if x]
    return cmd


def validate_args(a, ap):
    if a.initrd and not a.kernel:
        ap.error("--initrd needs --kernel")
    for label, path in (("ISO", a.iso), ("disk", a.disk), ("kernel", a.kernel), ("initrd", a.initrd)):
        if path and not os.path.isfile(path):
            ap.error("%s file not found: %s" % (label, path))
    if a.actions and not os.path.isfile(a.actions):
        ap.error("actions file not found: " + a.actions)
    if a.ovmf and not os.path.isfile(a.ovmf):
        ap.error("OVMF file not found: " + a.ovmf)
    if a.ovmf_vars and not os.path.isfile(a.ovmf_vars):
        ap.error("OVMF VARS file not found: " + a.ovmf_vars)
    if a.expect is not None:
        if not a.serial:
            ap.error("--expect needs --serial so the output can be read")
        try:
            re.compile(a.expect)
        except re.error as e:
            ap.error("bad --expect pattern: %s" % e)
    if a.expect_early and a.expect is None:
        ap.error("--expect-early needs --expect")
    if a.seconds <= 0:
        ap.error("--seconds must be at least 1")
    if a.mem <= 0 or a.cpus <= 0:
        ap.error("--mem and --cpus must be positive")
    if a.actions:
        try:
            parse_actions(a.actions)
        except (OSError, ValueError) as e:
            ap.error("actions file error: %s" % e)


def serial_matched(path, pattern):
    """Quiet check used while waiting with --expect-early."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return False
    return re.search(pattern, text) is not None


def check_expect(path, pattern):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError as e:
        print("could not read serial log for --expect: %s" % e)
        return False
    if re.search(pattern, text) is None:
        print("serial expectation not found: %s" % pattern)
        return False
    print("serial expectation matched: %s" % pattern)
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--iso", help="boot this ISO from a virtual CD drive")
    src.add_argument("--disk", help="boot this disk image (qcow2 or raw)")
    src.add_argument("--kernel", help="boot this kernel/bzImage/Image directly")
    ap.add_argument("--initrd", help="initrd for --kernel")
    ap.add_argument("--append", default="console=ttyS0", help="kernel command line for --kernel")
    ap.add_argument("--machine", "-M", help="QEMU machine type (for example virt for arm64)")
    ap.add_argument("--cpu", help="QEMU CPU model (for example cortex-a57 for arm64)")
    ap.add_argument("--vga", default="auto",
                    help="VGA device: auto (default; std on x86, skipped on arm/aarch64), or none/DEVICE")
    ap.add_argument("--uefi", action="store_true", help="boot with OVMF (UEFI) firmware")
    ap.add_argument("--ovmf", help="OVMF CODE firmware file, if not in a standard place")
    ap.add_argument("--ovmf-vars", help="OVMF VARS file to pair with --ovmf (found next to it by default)")
    ap.add_argument("--mem", type=int, default=4096, help="RAM in MB (default 4096)")
    ap.add_argument("--cpus", type=int, default=2, help="CPU count (default 2)")
    ap.add_argument("--seconds", type=int, default=90,
                    help="seconds to wait before the actions/screenshot, or after the last action")
    ap.add_argument("--shot", help="save a PNG screenshot here")
    ap.add_argument("--serial", help="save the serial/console log here")
    ap.add_argument("--expect", help="regex that must match the serial log; fails the run otherwise")
    ap.add_argument("--expect-early", action="store_true",
                    help="stop waiting as soon as --expect matches the serial log")
    ap.add_argument("--actions", help="actions file to drive a longer run (see the module docstring)")
    ap.add_argument("--disk-if", default="virtio", choices=["virtio", "ide", "scsi", "usb", "floppy"],
                    help="bus for --disk (default virtio; ide boots plain BIOS boot sectors reliably)")
    ap.add_argument("--disk-format", default="auto", choices=["auto", "raw", "qcow2"],
                    help="format for --disk (default auto: sniff qcow2 magic, else raw)")
    ap.add_argument("--no-kvm", action="store_true", help="do not use KVM")
    ap.add_argument("--dry-run", action="store_true", help="print the QEMU command and exit without booting")
    ap.add_argument("--qemu", default="qemu-system-x86_64", help="QEMU binary")
    ap.add_argument("qemu_args", nargs=argparse.REMAINDER, help="extra QEMU args after --")
    a = ap.parse_args()

    validate_args(a, ap)
    if not a.dry_run and shutil.which(a.qemu) is None and not os.path.isfile(a.qemu):
        ap.error("QEMU not found: " + a.qemu)

    tmp = tempfile.mkdtemp(prefix="qemu-boot-")
    proc = None
    log = None
    try:
        if a.serial:
            parent = os.path.dirname(os.path.abspath(a.serial))
            if parent:
                os.makedirs(parent, exist_ok=True)
        try:
            cmd = build_command(a, tmp)
        except (OSError, ValueError) as e:
            print("cannot build QEMU command: %s" % e)
            return 1

        print("+ " + " ".join(cmd))
        if a.dry_run:
            return 0

        log = open(os.path.join(tmp, "qemu.out"), "wb")
        try:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
        except OSError as e:
            print("QEMU failed to start: %s" % e)
            return 1

        exited_early = False
        matched_early = False
        ok = True
        waited = 0
        while waited < a.seconds:
            if proc.poll() is not None:
                exited_early = True
                break
            time.sleep(1)
            waited += 1
            if proc.poll() is not None:
                exited_early = True
                break
            if a.expect_early and serial_matched(a.serial, a.expect):
                matched_early = True
                break

        results = []
        if matched_early:
            print("serial expectation matched early after %d s" % waited)
        if exited_early:
            matched = a.expect is not None and check_expect(a.serial, a.expect)
            if matched and not a.actions and not a.shot:
                print("QEMU exited early after the expected serial output")
            else:
                print("QEMU exited before the boot check finished")
                ok = False
        elif ok and matched_early and not a.actions and not a.shot:
            # No monitor work is needed. The guest may still be running or may
            # already be powering off after printing the marker, so do not race
            # it with a monitor connection.
            if a.expect is not None and not check_expect(a.serial, a.expect):
                ok = False
        elif ok:
            try:
                mon = Monitor(os.path.join(tmp, "monitor.sock"))
            except OSError as e:
                print("monitor failed:", e)
                mon = None
                ok = False
            if mon is not None:
                try:
                    if a.actions:
                        if not run_actions(mon, a.actions, results):
                            ok = False
                    if a.shot:
                        good, reply = screendump(mon, a.shot)
                        if not good:
                            print("no screenshot was written:", a.shot, reply.strip())
                            ok = False
                        else:
                            print("screenshot:", a.shot, os.path.getsize(a.shot), "bytes")
                    if a.expect is not None and not check_expect(a.serial, a.expect):
                        ok = False
                finally:
                    try:
                        mon.cmd("quit", timeout=5.0)
                    except OSError:
                        pass
                    mon.close()
        if proc.poll() is None:
            if matched_early:
                # A marker-only early stop does not need a graceful guest
                # shutdown; the boot proof is already complete.
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
            else:
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        pass
        log.close()
        log = None

        try:
            with open(os.path.join(tmp, "qemu.out"), "rb") as f:
                qout = f.read().decode("utf-8", "replace").strip()
        except OSError:
            qout = ""
        if qout:
            print("--- qemu output ---")
            print(qout[-2000:])
        if a.serial and os.path.exists(a.serial):
            print("serial log:", a.serial, os.path.getsize(a.serial), "bytes")
        if not ok:
            print("BOOT CHECK FAILED")
            return 1
        print("BOOT CHECK DONE")
        return 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        if log is not None:
            log.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
