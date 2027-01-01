# os-kit state

## What it does

- `bin/qemu-boot.py` - headless QEMU boot harness for ISO, disk and direct
  kernel boots; BIOS or UEFI (OVMF); actions file (wait/shot/key/type/hmp/note);
  serial log with `--expect` regex; PNG screenshots verified by signature;
  `--dry-run`; safe temp/process cleanup. Direct kernel boots accept
  `--machine`/`-M`, `--cpu`, and `--vga auto|none|DEVICE` (default `auto`
  emits `-vga std` on x86 and skips it for arm/aarch64 QEMU binaries). If QEMU
  exits early after the serial log matches `--expect` (and no screenshot or
  actions were requested), the run succeeds.
- `bin/iso-check.py` - ISO 9660 / El Torito / hybrid MBR-GPT checker with
  `--expect-label`, `--require-boot`, `--has PATH`, `--list`, `--json`.
- `bin/release-sums.sh` - write/verify `SHA256SUMS`.
- `bin/release-check.sh` - verify `SHA256SUMS`, every ISO listed, every ISO
  passes `iso-check.py` (`--require-boot`, `--expect-label`).
- `tests/` - selftest (no QEMU), unit tests, pure-Python boot sector + El
  Torito ISO generators, real QEMU proof script and proof artifacts.

## Tests

`bash tests/selftest.sh` passes here (no QEMU): syntax, qemu-boot unit tests,
iso-check tests (synthetic boot/non-boot ISO, truncation, bad catalog,
hybrid signatures), release-sums round trips, release-check pass/fail cases,
dry-run command building. `python3 tests/test_qemu_boot.py` passes with 76
`ok:` checks, including the new arm64 direct-kernel dry-run command, explicit
and `none` VGA handling, and fake-QEMU tests for early exit with and without
the expected serial marker.

`bash tests/qemu_proof.sh --qemu /tmp/qproof/qemu --out tests/proof` passed
here on 2027-01-01 with locally unpacked Ubuntu 24.04 QEMU 8.2.2 packages
(no root; see README). Real ISO (El Torito no-emulation) and raw disk boots
ran under BIOS/TCG with `--no-kvm --mem 256`; both serial logs are
`OSKIT_QEMU_BOOT_OK\n` (18 bytes); PNG shots 720x400 (iso 3144 B, disk 3168 B);
`hmp info status` -> `VM status: running`; exit 0.

## Adoption and real CI proofs

Pinned revision for both projects: `16ff925601b995364248ede06eaa6471fd9618db`
(local code commit `63baf16`; previously `13805b3f37ed79386331aeb994d9088fb5588adf`).

- **halcora** (historical commit `7d699e1`, workflow `cf1975c`): `scripts/os-kit.sh`
  wrapper; `iso/build.sh` checks each ISO with `iso-check.py --require-boot`
  and writes `SHA256SUMS` with `release-sums.sh write`; `.github/workflows/iso.yml`
  uses `release-sums.sh write` and `release-check.sh --require-boot`. Real CI
  run `53106018749` on `cf1975c` completed `success`: all 3 jobs (`Build lite
  ISO`, `Build full ISO`, `Publish prealpha release`) passed using the then
  pinned kit. No wrapper logic changes were needed. Wrapper was also tested
  locally (ISO check, sums write, release check, tampered ISO rejected) and
  with a fresh pinned fetch; no Arch/mkarchiso build was run locally.
  The wrapper was re-pinned to `16ff925601b995364248ede06eaa6471fd9618db`
  in local commit `37d93ab` and pushed to `main` as remote commit
  `0cf9d740db12406649829f3c83f64c83237c07da`.
- **linux-7.3.5-kernel** (historical commit `04adf48`): `merge/scripts/os-kit.sh`
  wrapper, `merge/OS-KIT.md` and a root README boot/release section.
  `.github/workflows/os-kit.yml` was first added in
  `69d0b4843f68bda878658aec7919b21036163efb` (push head `69d0b48`): real CI
  run `53109575354` on `69d0b48` completed `success`; all steps passed
  (`Check wrapper syntax`, `Prepare dummy release artifacts and a tiny bootable
  ISO`, `Check qemu-boot help and command dry-run`, `Check checksums, ISO check
  and release folder`, `Confirm the pinned os-kit commit was fetched`).
  Existing repo `CI` run triggered by the same push (`53109575393`) also
  completed `success`. The workflow proved pinned wrapper fetch,
  `release-sums.sh`, `iso-check.py`, `release-check.sh` and
  `qemu-boot.py --help/--dry-run`.
  Round 2 kernel push `c129989f70e94726f7dabfbc6c048b9e48d7ded4` re-pins the
  wrapper to `16ff925601b995364248ede06eaa6471fd9618db` and adds a
  `kernel-boot` job to `.github/workflows/os-kit.yml`: it installs the kernel
  build dependencies plus `qemu-system-arm`, `cpio` and `ipxe-qemu`, builds the
  arm64 `Image` through `merge/scripts/ci-kernel-build.sh`, creates a minimal
  static initramfs whose `/init` prints `OSKIT_KERNEL_BOOT_OK`, then boots the
  Image with `qemu-boot.py --kernel` (`--qemu qemu-system-aarch64 --machine
  virt --cpu cortex-a57 --vga none --no-kvm --expect OSKIT_KERNEL_BOOT_OK`)
  and always uploads `kernel-boot-log`. `934af5a` added the always-upload and
  serial-tail diagnostics; `f8df69e843bf14508d1f769a52a37bd8c502b7cc` installs
  `ipxe-qemu` after the first boot attempt failed on a missing
  `efi-virtio.rom` option ROM on the runner.
  Final proof on workflow head `f8df69e843bf14508d1f769a52a37bd8c502b7cc`:
  - os-kit workflow run `53125730570` completed `success`; both jobs
    (`os-kit wrapper and tool checks`, `arm64 kernel Image build and QEMU
    boot`) passed.
  - The built arm64 Image was booted via `qemu-boot.py --kernel`; run log ends
    `serial expectation matched: OSKIT_KERNEL_BOOT_OK`. Downloaded artifact
    `kernel-boot-log` (artifact id `18395434647`) contains a 16,967-byte
    serial log showing Linux `7.3.5-gf8df69e843bf` starting on QEMU `virt` /
    `cortex-a57`, reaching `Run /init as init process` at 1.778 s, and
    printing `OSKIT_KERNEL_BOOT_OK`.
  - Kernel `CI` workflow run `53125730559` on the same head completed
    `success`.

## Bugs fixed in the kit

See README "Bugs found and fixed" (5 from the first halcora use; 7 from the
2027-01-01 round: monitor echo cleanup, comma escaping, qcow2 sniffing, PNG
validation, action failures, cleanup leaks, validation/--expect/--dry-run;
plus item 13 from round 2: arm64 direct kernel boot via `--machine`/`--cpu`
and automatic VGA skip, with early-exit `--expect` success).

## Final STATE status

This STATE.md update records the evidence above on top of code rev
`16ff925601b995364248ede06eaa6471fd9618db` (local `63baf16`). It is pushed
through the GitHub integration; the push CI run on the final head and its
conclusion are recorded in the final report.
