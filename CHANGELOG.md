# Changelog

All notable changes to os-kit are recorded here.

## Round 19 - 2027-01-02 (v0.5.1)

- Fixed `kit-check.yml` so it strips the `^{}` suffix from peeled annotated
tags. Before this the newest tag was read as `vX.Y.Z^{}}`, and a pinned tag
could be reported as unknown.

## Round 17 - 2027-01-02 (v0.5.0)

- Added `bin/image-shrink.sh`: shrink an ISO or disk image copy and verify the
  result without booting it. The original image is never modified.
- First real use: halcora's ISO workflow now runs `image-shrink.sh` on a copy of
  the built ISO as a smoke check.

## Round 4 - 2027-01-01

- Halcora uses `bin/qemu-boot.py` for a live ISO boot proof in CI.
- Fixed `bin/qemu-boot.py` to enable KVM only when `/dev/kvm` is readable and
  writable by the current user, with regression tests.
- Added this changelog and a short "Use this in 3 steps" section to the README.

## Round 3 - 2027-01-01

- Added `bin/qemu-install.py`: unattended install from an ISO to a qcow2 disk,
  then reboot the same disk and wait for a login marker.
- Added `--install-fail-expect` early stop and kept logs for diagnostics.
- Extended `--expect-early` so a serial marker stops a boot run without waiting
  for the full timeout.
- Proved full and lite ISO installs and disk boots in halcora CI (run
  `53153955563`).

## Round 2 - 2027-01-01

- Hardened `bin/qemu-boot.py`: monitor reply cleanup, comma escaping in QEMU
  file paths, qcow2 magic detection, PNG validation, action failure handling,
  cleanup on early returns, `--expect` and `--dry-run`.
- Added arm64 direct kernel boot support (`--machine`, `--cpu`, `--vga`).
- Added early-exit success when QEMU exits after the expected serial marker.
- Added ISO and release-folder checks and expanded unit tests.

## Round 1 - 2026-12-30

- Added `bin/qemu-boot.py` for headless ISO, disk and kernel boot proofs with
  BIOS or UEFI (OVMF), serial logs, screenshots, actions files and dry-run.
- Fixed quoting, PNG output, monitor reply reading and OVMF VARS lookup from
  the first Halcora use.
- Added `bin/iso-check.py`, `bin/release-sums.sh`, `bin/release-check.sh`,
  selftests and a real QEMU boot proof script.
