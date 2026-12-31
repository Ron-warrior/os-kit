#!/usr/bin/env python3
"""Boot an ISO, a disk or a kernel in QEMU headless, save the log and screenshots.

One harness for the OS projects (halcora and the Linux kernel repo):

  qemu-boot.py --iso halcora-full.iso --shot boot.png --serial boot.log
  qemu-boot.py --disk installed.qcow2 --uefi --shot desktop.png
  qemu-boot.py --kernel arch/x86/boot/bzImage --initrd initrd.img --append "console=ttyS0" --serial klog.txt
  qemu-boot.py --iso halcora.iso --actions steps.txt

An actions file drives a longer run, one step per line:

  wait 20                     wait that many seconds
  shot shots/01-first.png     save a PNG screenshot now
  key ret                     send one QEMU key name (ret, spc, esc, a, shift-a)
  type hello world            type text through the keyboard
  hmp info status             send one raw QEMU monitor command
  note looked right           print a note into the run output

It starts QEMU with no window, waits, takes the screenshots, then quits QEMU
and prints what it got. Exit code 1 when QEMU failed to start, exited early,
or a screenshot could not be written.
"""

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time

OVMF_CODE_PATHS = [
    "/usr/share/edk2/x64/OVMF_CODE.4m.fd",
    "/usr/share/edk2/x64/OVMF_CODE.fd",
    "/usr/share/OVMF/OVMF_CODE_4M.fd",
    "/usr/share/OVMF/OVMF_CODE.fd",
    "/usr/share/qemu/OVMF.fd",
]
OVMF_VARS_PATHS = [
    "/usr/share/edk2/x64/OVMF_VARS.4m.fd",
    "/usr/share/edk2/x64/OVMF_VARS.fd",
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


class Monitor:
    """One connection to the QEMU monitor socket."""

    def __init__(self, sock_path, connect_timeout=20.0):
        deadline = time.time() + connect_timeout
        while True:
            try:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.settimeout(1.0)
                self.sock.connect(sock_path)
                break
            except OSError:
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
        text = out.decode("utf-8", "replace")
        return text

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def hmp_quote(path):
    """Quote a filename for the QEMU monitor."""
    return '"' + os.path.abspath(path).replace('"', '\\"') + '"'


def screendump(mon, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    if os.path.exists(path):
        os.remove(path)
    reply = mon.cmd("screendump " + hmp_quote(path) + " -f png")
    for _ in range(60):
        if os.path.exists(path) and os.path.getsize(path) > 0:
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
    with open(actions_path, "r", encoding="utf-8") as f:
        lines = [ln.rstrip("\n") for ln in f]
    for n, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        verb, _, rest = line.partition(" ")
        verb = verb.lower()
        rest = rest.strip()
        if verb == "wait":
            time.sleep(float(rest or 5))
        elif verb == "shot":
            ok, _ = screendump(mon, rest)
            print(("screenshot: " if ok else "MISSING screenshot: ") + rest)
            results.append((rest, ok))
        elif verb == "key":
            send_key(mon, rest or "ret")
        elif verb == "type":
            send_text(mon, rest)
        elif verb == "hmp":
            print("hmp> " + rest)
            print(mon.cmd(rest).strip())
        elif verb == "note":
            print("note: " + rest)
        else:
            print("unknown action on line %d: %s" % (n, line))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--iso", help="boot this ISO from a virtual CD drive")
    src.add_argument("--disk", help="boot this disk image (qcow2 or raw)")
    src.add_argument("--kernel", help="boot this bzImage/kernel directly")
    ap.add_argument("--initrd", help="initrd for --kernel")
    ap.add_argument("--append", default="console=ttyS0", help="kernel command line for --kernel")
    ap.add_argument("--uefi", action="store_true", help="boot with OVMF (UEFI) firmware")
    ap.add_argument("--ovmf", help="OVMF CODE firmware file, if not in a standard place")
    ap.add_argument("--ovmf-vars", help="OVMF VARS file to pair with --ovmf (found next to it by default)")
    ap.add_argument("--mem", type=int, default=4096, help="RAM in MB (default 4096)")
    ap.add_argument("--cpus", type=int, default=2, help="CPU count (default 2)")
    ap.add_argument("--seconds", type=int, default=90, help="seconds to wait before the screenshot, or after the last action")
    ap.add_argument("--shot", help="save a PNG screenshot here")
    ap.add_argument("--serial", help="save the serial/console log here")
    ap.add_argument("--actions", help="actions file to drive a longer run (see the module docstring)")
    ap.add_argument("--no-kvm", action="store_true", help="do not use KVM")
    ap.add_argument("--qemu", default="qemu-system-x86_64", help="QEMU binary")
    ap.add_argument("qemu_args", nargs=argparse.REMAINDER, help="extra QEMU args after --")
    a = ap.parse_args()

    if a.initrd and not a.kernel:
        ap.error("--initrd needs --kernel")
    if a.actions and not os.path.isfile(a.actions):
        ap.error("actions file not found: " + a.actions)
    if shutil.which(a.qemu) is None and not os.path.isfile(a.qemu):
        ap.error("QEMU not found: " + a.qemu)

    tmp = tempfile.mkdtemp(prefix="qemu-boot-")
    sock = os.path.join(tmp, "monitor.sock")
    cmd = [a.qemu, "-m", str(a.mem), "-smp", str(a.cpus), "-display", "none", "-vga", "std", "-no-reboot"]
    if not a.no_kvm and os.path.exists("/dev/kvm"):
        cmd += ["-enable-kvm", "-cpu", "host"]

    if a.iso:
        cmd += ["-cdrom", a.iso, "-boot", "d"]
    elif a.disk:
        fmt = "raw" if a.disk.endswith(".img") else "qcow2"
        cmd += ["-drive", "file=" + a.disk + ",format=" + fmt + ",if=virtio", "-boot", "c"]
    else:
        cmd += ["-kernel", a.kernel, "-append", a.append]
        if a.initrd:
            cmd += ["-initrd", a.initrd]

    if a.uefi or a.ovmf:
        code = a.ovmf or first_existing(OVMF_CODE_PATHS)
        if not code:
            ap.error("OVMF firmware not found; pass --ovmf FILE")
        vars_src = a.ovmf_vars
        if not vars_src and a.ovmf:
            vars_src = sibling_vars(a.ovmf)
        if not vars_src:
            vars_src = first_existing(OVMF_VARS_PATHS)
        if vars_src:
            vars_copy = os.path.join(tmp, "OVMF_VARS.fd")
            with open(vars_src, "rb") as src_f, open(vars_copy, "wb") as dst_f:
                shutil.copyfileobj(src_f, dst_f)
            cmd += [
                "-drive", "if=pflash,format=raw,readonly=on,file=" + code,
                "-drive", "if=pflash,format=raw,file=" + vars_copy,
            ]
        else:
            cmd += ["-bios", code]

    if a.serial:
        parent = os.path.dirname(os.path.abspath(a.serial))
        if parent:
            os.makedirs(parent, exist_ok=True)
        cmd += ["-serial", "file:" + a.serial]
    else:
        cmd += ["-serial", "none"]
    cmd += ["-monitor", "unix:" + sock + ",server,nowait"]
    if a.qemu_args:
        extra = a.qemu_args[1:] if a.qemu_args[0] == "--" else a.qemu_args
        cmd += [x for x in extra if x]

    print("+ " + " ".join(cmd))
    log = open(os.path.join(tmp, "qemu.out"), "wb")
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)

    ok = True
    waited = 0
    while waited < a.seconds:
        if proc.poll() is not None:
            ok = False
            break
        time.sleep(1)
        waited += 1

    results = []
    if ok:
        try:
            mon = Monitor(sock)
        except OSError as e:
            print("monitor failed:", e)
            mon = None
            ok = False
        if mon is not None:
            if a.actions:
                run_actions(mon, a.actions, results)
                if any(not good for _, good in results):
                    ok = False
            if a.shot:
                good, reply = screendump(mon, a.shot)
                if not good:
                    print("no screenshot was written:", a.shot, reply.strip())
                    ok = False
                else:
                    print("screenshot:", a.shot, os.path.getsize(a.shot), "bytes")
            try:
                mon.cmd("quit", timeout=5.0)
            except OSError:
                pass
            mon.close()

    if proc.poll() is None:
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    log.close()

    qout = open(os.path.join(tmp, "qemu.out"), "rb").read().decode("utf-8", "replace").strip()
    if qout:
        print("--- qemu output ---")
        print(qout[-2000:])
    if a.serial and os.path.exists(a.serial):
        print("serial log:", a.serial, os.path.getsize(a.serial), "bytes")
    shutil.rmtree(tmp, ignore_errors=True)
    if not ok:
        print("BOOT CHECK FAILED")
        return 1
    print("BOOT CHECK DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
