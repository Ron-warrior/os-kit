# os-kit

Shared tools for the OS projects: halcora and the Linux kernel repo.

Both projects build a system image and must prove it boots. This repo holds that
one set of tools so the second project does not write it again.

## What is in it

- `bin/qemu-boot.py` - boot an ISO, a disk or a kernel in QEMU with no window.
  It waits, saves the serial log, takes a PNG screenshot through the QEMU
  monitor, then quits. BIOS or UEFI (OVMF).
- `bin/release-sums.sh` - write or verify `SHA256SUMS` for release assets.
- `tests/selftest.sh` - checks that need no QEMU (syntax plus a release-sums round trip).

## What does not belong here

- Project files: halcora packages, themes, the kernel source tree.
- Anything tied to one distro name or one kernel version.

## Use it

```
# halcora live ISO, BIOS, screenshot after 90 s
bin/qemu-boot.py --iso out/halcora-full.iso --serial live.log --shot proof/live.png

# halcora installed disk, UEFI
bin/qemu-boot.py --disk installed.qcow2 --uefi --serial installed.log --shot proof/installed.png

# Linux kernel with an initramfs, console on the serial log
bin/qemu-boot.py --kernel arch/x86/boot/bzImage --initrd initramfs.cpio.gz \
    --append "console=ttyS0 rdinit=/init" --serial kernel.log --shot proof/kernel.png

# release assets
bin/release-sums.sh write dist
bin/release-sums.sh verify dist
```

Run it from a clone, or copy `bin/` into the project. It needs `python3` and
`qemu-system-x86_64`; KVM is used when `/dev/kvm` exists.

## Status

- halcora: uses the same steps by hand today. Adopt this harness when the
  halcora chat next runs its QEMU proof.
- Linux kernel repo: not adopted yet. Use it for the first QEMU boot test of a
  built kernel.
- `qemu-boot.py` has syntax checks and `--help` tested. Its first real boot is
  still to be run in a project with QEMU installed.
