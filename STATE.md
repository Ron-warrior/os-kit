# os-kit state

## What it does

- `bin/qemu-boot.py` - headless QEMU boot harness for ISO, disk and direct
  kernel boots; BIOS or UEFI (OVMF); actions file (wait/shot/key/type/hmp/note);
  serial log with `--expect` regex; PNG screenshots verified by signature;
  `--dry-run`; safe temp/process cleanup.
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
dry-run command building.

`bash tests/qemu_proof.sh --qemu /tmp/qproof/qemu --out tests/proof` passed
here on 2027-01-01 with locally unpacked Ubuntu 24.04 QEMU 8.2.2 packages
(no root; see README). Real ISO (El Torito no-emulation) and raw disk boots
ran under BIOS/TCG with `--no-kvm --mem 256`; both serial logs are
`OSKIT_QEMU_BOOT_OK\n` (18 bytes); PNG shots 720x400 (iso 3144 B, disk 3168 B);
`hmp info status` -> `VM status: running`; exit 0.

## Adoption

- halcora: boot proofs already made with os-kit `bin/qemu-boot.py` (script
  copied on 2026-12-30). Adoption through the kit repo is tracked in the
  halcora repo README/STATE.
- linux-7.3.5-kernel: not adopted yet in this kit state.

## Bugs fixed in the kit

See README "Bugs found and fixed" (5 from first halcora use; 7 from the
2027-01-01 round: monitor echo cleanup, comma escaping, qcow2 sniffing, PNG
validation, action failures, cleanup leaks, validation/--expect/--dry-run).
