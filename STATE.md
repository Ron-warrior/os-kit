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

## Adoption and real CI proofs

Pinned revision for both projects: `13805b3f37ed79386331aeb994d9088fb5588adf`.

- **halcora** (commit `7d699e1`, workflow `cf1975c`): `scripts/os-kit.sh`
  wrapper; `iso/build.sh` checks each ISO with `iso-check.py --require-boot`
  and writes `SHA256SUMS` with `release-sums.sh write`; `.github/workflows/iso.yml`
  uses `release-sums.sh write` and `release-check.sh --require-boot`. Real CI
  run `53106018749` on `cf1975c` completed `success`: all 3 jobs (`Build lite
  ISO`, `Build full ISO`, `Publish prealpha release`) passed using the pinned
  kit. No wrapper changes were needed. Wrapper was also tested locally (ISO
  check, sums write, release check, tampered ISO rejected) and with a fresh
  pinned fetch; no Arch/mkarchiso build was run locally.
- **linux-7.3.5-kernel** (commit `04adf48`): `merge/scripts/os-kit.sh` wrapper,
  `merge/OS-KIT.md` and a root README boot/release section.
  `.github/workflows/os-kit.yml` added in
  `69d0b4843f68bda878658aec7919b21036163efb` (push head `69d0b48`): real CI
  run `53109575354` on `69d0b48` completed `success`; all steps passed
  (`Check wrapper syntax`, `Prepare dummy release artifacts and a tiny bootable
  ISO`, `Check qemu-boot help and command dry-run`, `Check checksums, ISO check
  and release folder`, `Confirm the pinned os-kit commit was fetched`). The
  workflow proves pinned wrapper fetch, `release-sums.sh`, `iso-check.py`,
  `release-check.sh` and `qemu-boot.py --help/--dry-run`. Existing repo `CI`
  run triggered by the same push (`53109575393`) also completed `success`. No
  full kernel build or QEMU kernel boot was run locally. Proof-time remote kit
  head `bf38460`; this STATE.md update is committed on top and triggers a fresh
  CI run (`selftest` + `qemu-proof`). Local selftest head `26ba2f9`. CI had
  passed on the same code at trigger head `a8888d8` (run `53106679078`).

## Bugs fixed in the kit

See README "Bugs found and fixed" (5 from first halcora use; 7 from the
2027-01-01 round: monitor echo cleanup, comma escaping, qcow2 sniffing, PNG
validation, action failures, cleanup leaks, validation/--expect/--dry-run).
