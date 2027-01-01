# os-kit state

Date: 2027-01-01 (round 3)

## What it does

- `bin/qemu-boot.py` - headless QEMU boot harness for ISO, disk and direct
  kernel boots; BIOS or UEFI (OVMF); actions file (wait/shot/key/type/hmp/note);
  serial log with `--expect` regex; PNG screenshots verified by signature;
  `--dry-run`; safe temp/process cleanup. Direct kernel boots accept
  `--machine`/`-M`, `--cpu`, and `--vga auto|none|DEVICE` (default `auto`
  emits `-vga std` on x86 and skips it for arm/aarch64 QEMU binaries). If QEMU
  exits early after the serial log matches `--expect` (and no screenshot or
  actions were requested), the run succeeds.
- `bin/qemu-install.py` - **round 3 unattended install and disk-boot proof**:
  boots an installer ISO plus a qcow2 target disk (attached with `-drive` in the
  install phase), appends kernel options (`--install-append`), waits for an
  install success marker (`--install-expect`), stops early on an install
  failure marker (`--install-fail-expect`) and keeps the failure log, removes
  the ISO and reboots the same qcow2 disk, then waits for a login marker
  (`--login-expect`). Supports `--no-kvm` TCG fallback, custom disk size,
  memory, CPUs, log directory and fail-fast diagnostics.
- `bin/iso-check.py` - ISO 9660 / El Torito / hybrid MBR-GPT checker with
  `--expect-label`, `--require-boot`, `--has PATH`, `--list`, `--json`.
- `bin/release-sums.sh` - write/verify `SHA256SUMS`.
- `bin/release-check.sh` - verify `SHA256SUMS`, every ISO listed, every ISO
  passes `iso-check.py` (`--require-boot`, `--expect-label`).
- `tests/` - selftest (no QEMU), unit tests, pure-Python boot sector + El
  Torito ISO generators, real QEMU proof script and proof artifacts, and
  `test_qemu_install.py` covering ISO + disk attachment, reboot without ISO,
  comma escaping, early failure and fail-fast behavior.

## Tests

Round 3 final local QA (`work/push/round3/qa/run-final.sh`, 2027-01-01) passes:
- `bash tests/selftest.sh` - syntax, qemu-boot/iso-check/release-sums/
  release-check dry runs and fail cases; `os-kit selftest passed`.
- `python3 tests/test_qemu_boot.py` - 76+ checks, including arm64
  direct-kernel dry run, explicit/`none` VGA and early-exit marker behavior.
- `python3 tests/test_qemu_install.py` - install command puts `-cdrom` and the
  qcow2 target disk in phase 1, disk only in phase 2, combines success/failure
  expectations and stops on the failure marker.
- `bash tests/qemu_proof.sh --qemu /tmp/qproof/qemu --out /tmp/oskit-qa-proof2`
  - real ISO and raw disk boots under BIOS/TCG, serial markers and PNG shots
  passed, exit 0.

## Adoption and real CI proofs

Round 3 pinned revision (halcora):
`007488e4aed34e2a62a9e837ba2fce18d3488a8b` (local code commit `9fa94f0`).

- **halcora** (round 3): `scripts/os-kit.sh` pins `007488e...` and allowlists
  `qemu-install.py`; local commit `2202301`, remote applied patch commit
  `e940148f50cc74b0f9e4f36e2d73f7a5f31dbc40`. `iso.yml` workflow commit
  `87c204d` added the `install-proof` matrix (full and lite), and follow-up
  `6d7e7aea64e1b4ab93563c6d89d329d7fc2e3159` removed the Ubuntu-only QEMU
  packages (`qemu-system-x86`, `qemu-img`, `ipxe-qemu`) from the Arch build
  container while keeping them in the Ubuntu install-proof job. Overlay hooks:
  `halcora-autoinstall` and `halcora-autoinstall.service` run the installer
  when `halcora.autoinstall=1`, write `HALCORA_INSTALL_OK` on success and
  `HALCORA_INSTALL_FAILED` on failure; the installed system prints
  `HALCORA_INSTALLED_LOGIN_READY` after reboot. The install-proof job runs
  `scripts/os-kit.sh qemu-install.py` for each tier and always uploads
  `proof/` logs and serial tails. Real CI run `53153955563` on `6d7e7` completed
  success on 2027-01-01: both full and lite ISOs built and uploaded;
  `Install lite ISO and boot from disk` (job `164607662302`) and
  `Install full ISO and boot from disk` (job `164607662417`) passed, proving
  unattended install to qcow2 and boot from disk with both markers, and the
  prealpha release published.
- **linux-7.3.5-kernel** (historical): wrapper pinned to
  `16ff925601b995364248ede06eaa6471fd9618db`. CI run `53125730570` passed the
  arm64 kernel build and QEMU boot proof (`OSKIT_KERNEL_BOOT_OK` in the 16,967
  byte serial log); `CI` run `53125730559` also passed.
- **halcora historical** (rounds 1-2): commit `cf1975c` run `53106018749`
  passed full/lite ISO builds and prealpha publish; wrapper re-pin to
  `16ff925...` was pushed as `0cf9d74`.

## Bugs fixed in the kit

Round 3 fixes: qcow2 target disk is attached during the install phase, ISO is
removed for the disk reboot, comma escaping in QEMU drive options, install
failure marker stops early instead of waiting out the full timeout, and
`--install-fail-expect` support. Earlier rounds fixed monitor echo cleanup,
comma escaping, qcow2 sniffing, PNG validation, action failures, cleanup
leaks, validation/--expect/--dry-run, and arm64 direct kernel boot.

## Final STATE status

This STATE update records the round-3 revision and evidence on top of os-kit
code rev `007488e4aed34e2a62a9e837ba2fce18d3488a8b` (local `9fa94f0`). It is
pushed through the GitHub integration, which triggers a fresh push CI run on
the final head; its run ID and conclusion are recorded in the final report.
