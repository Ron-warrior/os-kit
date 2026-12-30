# os-kit

Shared tools for the OS projects: halcora and the Linux kernel repo.

Both projects build a system image and must prove it boots. This repo holds that
one set of tools so the second project does not write it again.

## What is in it

- `bin/qemu-boot.py` - boot an ISO, a disk or a kernel in QEMU with no window.
  It waits, saves the serial log, takes PNG screenshots through the QEMU
  monitor, then quits. BIOS or UEFI (OVMF). An optional actions file can wait,
  screenshot, press keys, type text and send monitor commands, so a whole
  install or first-run flow runs without a pair of hands.
- `bin/release-sums.sh` - write or verify `SHA256SUMS` for release assets.
- `tests/selftest.sh` - checks that need no QEMU (syntax, quoting and key-map
  checks, plus a release-sums round trip).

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

# a longer run driven by an actions file (wait / shot / key / type / hmp / note)
bin/qemu-boot.py --iso out/halcora-full.iso --serial run.log --actions steps.txt

# release assets
bin/release-sums.sh write dist
bin/release-sums.sh verify dist
```

Run it from a clone, or copy `bin/` into the project. It needs `python3` and
`qemu-system-x86_64`; KVM is used when `/dev/kvm` exists.

## Status

- halcora: adopted on 2026-12-30. Every halcora boot proof (full ISO on BIOS and
  UEFI, lite ISO on BIOS, installer run, installed disk) was made with this
  script.
- Linux kernel repo: not adopted yet. Use it for the first QEMU boot test of a
  built kernel.
- First real use (halcora, 2026-12-30) found and fixed five bugs: an unquoted
  screenshot path, PPM output instead of PNG, a monitor reply reader that
  stopped at the banner instead of the prompt, split OVMF VARS files not being
  found next to the CODE file, and no way to drive a run once it started (now
  `--actions`). `tests/test_qemu_boot.py` covers the quoting, key map and OVMF
  pairing without QEMU; a full boot still needs QEMU and KVM.
