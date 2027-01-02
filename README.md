# os-kit

Shared tools for the OS projects: halcora and the Linux kernel repo.

Both projects build a system image and must prove it boots. This repo holds that
one set of tools so the second project does not write it again.

Used by: halcora at 452a2cd53f703cb81e698cb9960cc47063ae8575, linux-7.3.5-kernel at 13805b3f37ed79386331aeb994d9088fb5588adf. The linux-7.3.5-kernel pin was not verified by this chat because the kernel repo was out of scope.

## Kits

os-kit is part of the kit set. The other kits are
[ai-wire](https://github.com/Ron-warrior/ai-wire),
[web-kit](https://github.com/Ron-warrior/web-kit) and
[android-kit](https://github.com/Ron-warrior/android-kit). See
[docs/KITS-INDEX.md](docs/KITS-INDEX.md) for the full index.

To add os-kit to an app repository, see [docs/ADOPT.md](docs/ADOPT.md).

## One-command upgrade

From an os-kit checkout, run:

```sh
tools/kit-upgrade.sh /path/to/app            # upgrade to the newest tag
tools/kit-upgrade.sh --check /path/to/app    # report behind, change nothing
tools/kit-upgrade.sh /path/to/app v0.3.0     # upgrade to a named tag
```

It updates `OS_KIT_REV` in `scripts/os-kit.sh`, any pin default in
`scripts/kit-pin.sh`, workflow caller refs for os-kit (`Kit check`, release
sync and any other caller), and the README kit line. It prints a unified diff
and does not commit or push. An unknown target tag fails and lists the tags
that exist.

## What is in it

- `bin/qemu-boot.py` - boot an ISO, a disk or a kernel in QEMU with no window.
  It waits, saves the serial log, checks optional expected serial text, takes
  PNG screenshots through the QEMU monitor, then quits. BIOS or UEFI (OVMF).
  An actions file can wait, screenshot, press keys, type text and send monitor
  commands, so a whole install or first-run flow runs without a pair of hands.
  `--dry-run` prints the QEMU command line without starting QEMU.
- `bin/qemu-install.py` - unattended install proof. It reads the installer
  kernel and initrd out of an ISO, creates the target qcow2 disk, boots the
  installer kernel with both the ISO (as a CD drive) and the target disk
  attached, waits for an install marker on the serial log, then boots the new
  disk alone and waits for a login marker. `--install-fail-expect REGEX` stops
  a failed install early instead of waiting for the timeout. `--dry-run`
  prints both QEMU commands. Logs stay in `--log-dir` on failure and the
  serial tail is printed to the job output.
- `bin/iso-check.py` - check an ISO 9660 image without mounting or booting it:
  volume descriptors, volume label, declared size (finds cut-off downloads),
  El Torito boot record and boot catalog checksum, bootable entry, top-level
  names, files inside the image (`--has`), and hybrid MBR/GPT detection.
- `bin/release-sums.sh` - write or verify `SHA256SUMS` for release assets.
- `bin/release-check.sh` - check a release folder: verify `SHA256SUMS`, every
  `.iso` is listed, and every `.iso` passes `iso-check.py`.
- `bin/image-shrink.sh` - report used and free space of an ISO or disk image,
  shrink a copy with the right tool when installed (`xorriso` for ISO,
  `e2fsck`/`resize2fs` for raw ext disks, `qemu-img` for qcow2), and verify the
  copy is not corrupt without mounting or booting it. The original is never
  modified, an output path equal to the input is refused, and the original
  SHA-256 is checked before and after.
- `tests/selftest.sh` - checks that need no QEMU (syntax, unit tests, ISO
  checks, release checksum round trips, dry runs).
- `tests/make_test_boot.py`, `tests/make_test_iso.py` - build a tiny 512-byte
  boot sector and a bootable El Torito ISO in pure Python (no xorriso, no root).
- `tests/qemu_proof.sh` - real boot proof: boots the generated ISO and a raw
  disk in QEMU, checks the serial marker and PNG screenshots. Prints `SKIP`
  and exits 0 when QEMU is not installed.
- `tests/proof/` - serial logs and PNG screenshots from a real run here.

## What does not belong here

- Project files: halcora packages, themes, the kernel source tree.
- Anything tied to one distro name or one kernel version.

## Use this in 3 steps

```sh
# 1. Get os-kit at the current revision.
git clone https://github.com/Ron-warrior/os-kit
git -C os-kit checkout 452a2cd53f703cb81e698cb9960cc47063ae8575

# 2. Boot an ISO in QEMU and prove the serial marker and screenshot.
python3 os-kit/bin/qemu-boot.py --iso out/your.iso \
  --serial proof/live.log --shot proof/live.png --expect "BOOT_OK"
# Add --uefi for OVMF, --no-kvm on hosts without KVM, or --actions proof/steps.txt.

# 3. Prove an unattended install, then check the ISO and release folder.
python3 os-kit/bin/qemu-install.py --iso out/your.iso \
  --disk proof/installed.qcow2 --install-append "console=ttyS0" \
  --install-expect INSTALL_OK --login-expect LOGIN_OK --log-dir proof/install
python3 os-kit/bin/iso-check.py out/your.iso --require-boot --expect-label YOUR_LABEL
bash os-kit/bin/release-sums.sh write dist
bash os-kit/bin/release-check.sh dist --require-boot --expect-label YOUR_LABEL
```

Change `out/your.iso`, `YOUR_LABEL` and the marker names to match your image.
`--install-append` must include the installer's unattended kernel options
(and a serial console such as `console=ttyS0` if your markers go to the serial
log). Replace the commit in step 1 when you adopt a newer os-kit revision. For
a release folder, put the ISO in `dist` first; `release-sums.sh write dist`
creates `SHA256SUMS`.

## Use it

```
# halcora live ISO, BIOS, screenshot after 90 s, fail unless the kernel prints BOOT_OK
bin/qemu-boot.py --iso out/halcora-full.iso --serial live.log --shot proof/live.png \
    --expect "BOOT_OK"

# halcora installed disk, UEFI
bin/qemu-boot.py --disk installed.qcow2 --uefi --serial installed.log --shot proof/installed.png

# Linux kernel with an initramfs, console on the serial log
bin/qemu-boot.py --kernel arch/x86/boot/bzImage --initrd initramfs.cpio.gz \
    --append "console=ttyS0 rdinit=/init" --serial kernel.log --shot proof/kernel.png

# arm64 kernel direct boot (virt machine, PL011 serial, no KVM/VGA)
bin/qemu-boot.py --qemu qemu-system-aarch64 --machine virt --cpu cortex-a57 --no-kvm \
    --kernel arch/arm64/boot/Image --initrd initramfs.cpio.gz \
    --append "console=ttyAMA0 rdinit=/init" --serial arm64.log --expect BOOT_OK

# a longer run driven by an actions file (wait / shot / key / type / hmp / note)
bin/qemu-boot.py --iso out/halcora-full.iso --serial run.log --actions steps.txt

# print the QEMU command without booting
bin/qemu-boot.py --iso out/halcora-full.iso --dry-run --no-kvm --mem 2048

# unattended install into a qcow2 disk, then boot that disk to login
bin/qemu-install.py --iso halcora-full.iso --disk installed.qcow2 \
    --install-append "archisobasedir=halcora archisolabel=HALCORA_202601 halcora.autoinstall=1 console=ttyS0" \
    --install-expect HALCORA_INSTALL_OK --install-fail-expect HALCORA_INSTALL_FAILED \
    --login-expect HALCORA_INSTALLED_LOGIN_READY --log-dir proof/full

# check one ISO, then a whole release folder
bin/iso-check.py halcora-full.iso --require-boot --expect-label Halcora --has boot/vmlinuz --list
bin/iso-check.py halcora-full.iso --json

# release assets
bin/release-sums.sh write dist
bin/release-sums.sh verify dist
bin/release-check.sh dist --require-boot --expect-label Halcora

# report used/free space and shrink a copy (original stays untouched)
bin/image-shrink.sh halcora-full.iso halcora-full.shrunk.iso
bin/image-shrink.sh installed.img installed.shrunk.img

# self-test (no QEMU) and real boot proof
bash tests/selftest.sh
bash tests/qemu_proof.sh          # uses qemu-system-x86_64 from PATH, or QEMU_BIN
```

`qemu-boot.py` options: `--iso FILE`, `--disk FILE` (qcow2 sniffed by magic,
raw otherwise; `--disk-format auto|raw|qcow2`, `--disk-if virtio|ide|scsi|usb|floppy`),
`--kernel FILE [--initrd FILE] [--append STRING]`, `--machine NAME` (`-M`),
`--cpu MODEL`, `--vga auto|none|DEVICE` (default `auto`: `std` on x86,
skipped on arm/aarch64), `--uefi` / `--ovmf CODE
[--ovmf-vars VARS]`, `--mem MB` (default 4096), `--cpus N`, `--seconds N`,
`--shot PNG`, `--serial LOG`, `--expect REGEX`, `--expect-early`, `--actions FILE`,
`--no-kvm`, `--dry-run`, `--qemu PATH`, extra QEMU args after `--`.

Actions file, one step per line:

```
wait 20                     wait that many seconds (default 5)
shot shots/01-first.png     save a PNG screenshot now
key ret                     send one QEMU key name (ret, spc, esc, a, shift-a)
type hello world            type text through the keyboard
hmp info status             send one raw QEMU monitor command
note looked right           print a note into the run output
```

Exit code: 0 on success, 1 when QEMU failed to start, exited early without a
matching `--expect`, a screenshot or serial log was not written, `--expect` did
not match, or an action failed; 2 on a usage error. If QEMU exits early after
printing the `--expect` marker (for example a kernel poweroff), the run still
succeeds.

Run it from a clone, or copy `bin/` into the project. It needs `python3` and
`qemu-system-x86_64`; KVM is used only when `/dev/kvm` exists and is readable
and writable by the current user (pass `--no-kvm` for TCG, or when KVM is not
usable). Use `--mem 256` on small test images.

## Boot proof (real QEMU, no root)

`tests/proof/` holds the logs and screenshots from a real run on 2027-01-01.
QEMU was not installed system-wide in that container (no root), so Ubuntu
24.04 `.deb` packages were downloaded with `apt-get download` under a temporary
apt state directory and unpacked with `dpkg-deb -x` into `/tmp/qemu-root`:

```
apt-get -o Dir::State::lists=/tmp/apt/lists -o Dir::Cache=/tmp/apt/cache update
cd /tmp/debs
apt-get -o Dir::State::lists=/tmp/apt/lists -o Dir::Cache=/tmp/apt/cache \
    download qemu-system-x86 qemu-system-common qemu-system-data seabios ipxe-qemu
# plus the shared libraries qemu needs (glib, pixman, slirp, aio, uring, ...);
# apt-get download them too if ldd reports a missing library
for d in /tmp/debs/*.deb; do dpkg-deb -x "$d" /tmp/qemu-root; done
```

A wrapper script set `LD_LIBRARY_PATH=/tmp/qemu-root/usr/lib/x86_64-linux-gnu:
/tmp/qemu-root/lib/x86_64-linux-gnu`, `QEMU_MODULE_DIR=/tmp/qemu-root/usr/lib/x86_64-linux-gnu/qemu`
and ran `/tmp/qemu-root/usr/bin/qemu-system-x86_64 -L /tmp/qemu-root/usr/share/qemu "$@"`.
Then, from the repo root:

```
bash tests/qemu_proof.sh --qemu /tmp/qproof/qemu --out tests/proof
```

Result: exit 0. The generated El Torito ISO and raw disk image booted under
BIOS/TCG (`--no-kvm --mem 256`), both serial logs contain
`OSKIT_QEMU_BOOT_OK` (18 bytes), and both screenshots are valid 720x400 PNGs
(iso 3144 bytes, disk 3168 bytes). The `hmp info status` action printed
`VM status: running`. On a machine with QEMU installed, just run
`bash tests/qemu_proof.sh` (no arguments). CI runs the same proof with
`apt-get install qemu-system-x86`.

## Bugs found and fixed

From the first real use (halcora, 2026-12-30):

1. Screenshot paths were not quoted for the QEMU monitor.
2. Screenshots were written as PPM instead of PNG.
3. The monitor reply reader stopped at the banner instead of the `(qemu)` prompt.
4. Split OVMF VARS files were not found next to the CODE file.
5. A run could not be driven after it started (now `--actions`).

From the second round (2027-01-01):

6. Monitor replies with readline redraws (`i`, `in`, `info`, ...) left garbled
   echo text in `hmp` output; `clean_reply` now drops the echo and escapes.
7. Paths with commas broke QEMU `file:` options; commas are now doubled.
8. Disk format was guessed from the file extension only; qcow2 is now sniffed
   by magic (`--disk-format` override).
9. A screenshot was reported as done as soon as the file existed, before the
   PNG header was written; `png_ok` now checks the signature and size.
10. Failed actions were only printed and the run still exited 0; any failed
    action now fails the run. Unknown actions and bad `wait` values are caught
    before QEMU starts.
11. Temp directory and QEMU process could leak on early returns; cleanup is in
    a `finally` block and the monitor socket is closed on failed connects.
12. `--expect` gives a real boot proof (fail when the serial marker is
    missing); `--dry-run` checks the command without booting; input files are
    validated before QEMU is started.
13. arm64 kernels could not boot cleanly: `-vga std` was always emitted, and
    there was no `--machine`/`--cpu`; arm64 now skips `-vga std` by default and
    takes `--machine` (`-M`) and `--cpu`. An early QEMU exit after the expected
    serial marker now succeeds.
14. Round 3 added `--expect-early` so a serial marker stops the wait before
    `--seconds` expires, and `bin/qemu-install.py` for the two-phase install +
    disk-boot proof. A marker-only early stop no longer races a monitor
    connection when the guest starts powering off right after the marker.

## Status

- halcora: adopted on 2026-12-30 and pinned at
  `452a2cd53f703cb81e698cb9960cc47063ae8575` in `scripts/os-kit.sh` on
  2027-01-01. ISO checks, `SHA256SUMS` and release checks call
  `bin/iso-check.py`, `bin/release-sums.sh` and `bin/release-check.sh`; every
  boot proof (full ISO on BIOS and UEFI, lite ISO on BIOS, installer run,
  installed disk) was made with this `bin/qemu-boot.py`. Full and lite
  unattended install and disk-boot proofs passed in CI run `53153955563`.
- linux-7.3.5-kernel: adopted on 2027-01-01, pinned at
  `13805b3f37ed79386331aeb994d9088fb5588adf` in `merge/scripts/os-kit.sh` and
  documented in `merge/OS-KIT.md` and the root README. No kernel boot proof has
  been recorded there yet.
- `tests/selftest.sh` passes here without QEMU. `tests/qemu_proof.sh` passes
  here with the locally unpacked QEMU; see `tests/proof/`.
