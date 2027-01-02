# os-kit state

Updated: 2027-01-02 (round 16)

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
- `tools/kit-upgrade.sh` - one-command pin upgrade with `--check`; rewrites the
  pin file and callers and prints a short diff.
- `tools/kit-doctor.sh` - scans a folder of app checkouts and prints a table of
  app, pinned version, newest version, behind/current and pin agreement;
  `--check` exits non-zero when any app is behind or out of sync; covered in
  `tests/selftest.sh`.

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

This historical Round 3 record is on top of os-kit code rev
`007488e4aed34e2a62a9e837ba2fce18d3488a8b` (local `9fa94f0`). Later Round 4,
Round 5 and Round 6 entries below record the newer kit heads and their observed
GitHub Actions run IDs and results.

## Round 4 (2027-01-01)

- Code commit: `452a2cd53f703cb81e698cb9960cc47063ae8575` (local equivalent
  `51b47d9`); README pin docs commit:
  `4bc3820a7d4af7da0fb6274ace4c52e9af9f062d` (local equivalent `0f9857f`).
  Fixes `bin/qemu-boot.py` so KVM is enabled only when `/dev/kvm` exists and
  is readable and writable by the current user, via `kvm_usable()` using
  `os.access(R_OK | W_OK)`; adds regression checks in
  `tests/test_qemu_boot.py`.
- Local checks: `bash tests/selftest.sh` passed; `python3
  tests/test_qemu_boot.py` passed with 83 `ok:` checks; `python3
  tests/test_qemu_install.py` passed with 51 `ok:` checks; `py_compile`
  passed.
- Bug fixed in the kit: restricted runners with an inaccessible `/dev/kvm` no
  longer get `-enable-kvm`; explicit `--no-kvm` still works, and Halcora keeps
  passing it when its runner cannot access `/dev/kvm`.
- Adopter: Halcora uses `bin/qemu-boot.py` for a real live ISO boot proof
  (`live-proof` matrix full/lite x BIOS/UEFI) and documents the os-kit command;
  Halcora pins code commit `452a2cd53f703cb81e698cb9960cc47063ae8575`.
  Real CI run `53169248269` on commit
  `23caaba2566263cd944735169076d37c9a1c3fa9` completed success on 2027-01-01:
  full and lite ISOs booted live on BIOS and UEFI/OVMF, all four legs passed
  with the `HALCORA_LIVE_READY` serial marker and desktop screenshot (artifacts
  `halcora-<tier>-<firmware>-live-proof`), and install-proof plus prealpha
  release also succeeded.
- README has the short "Use this in 3 steps" section with exact commands;
  `CHANGELOG.md` covers Rounds 1-4.
- Final Round 4 kit revision before this STATE commit:
  `4bc3820a7d4af7da0fb6274ace4c52e9af9f062d` (includes code commit
  `452a2cd53f703cb81e698cb9960cc47063ae8575` and the README pin update).
  This STATE update was pushed through the GitHub integration on top of that
  revision. No separate run ID for that historical Round 4 STATE head is
  recorded here; the Round 5 and Round 6 entries below record newer heads and
  their observed runs.

## Adoption (Round 4)

- Halcora `scripts/os-kit.sh` pins
  `452a2cd53f703cb81e698cb9960cc47063ae8575`; allowlist already includes
  `qemu-boot.py` and `qemu-install.py`.
- Halcora CI live proof ran full/lite ISO BIOS and UEFI boots with
  `qemu-boot.py`: run `53169248269` on commit
  `23caaba2566263cd944735169076d37c9a1c3fa9` completed success on 2027-01-01.
  All four legs passed (`HALCORA_LIVE_READY` serial marker + desktop
  screenshot; artifacts `halcora-<tier>-<firmware>-live-proof`); install-proof
  and prealpha release also succeeded.

## Round 5 (2027-01-01)

- `README.md` Used by line (real repositories):
  `Used by: halcora, linux-7.3.5-kernel.`
- Documentation-only kit update (`Used by` line and this STATE record); os-kit
  tooling is unchanged from Round 4. Round 4 history above is kept intact.
- Related Round 5 cleanup: Halcora's `prealpha` release body (release id
  `450410883`) was updated at `2027-01-01T22:28:30Z` with the short factual body at
  `work/push/round5/cleanup/halcora-prealpha-body.md` (1,222 bytes, 184 words);
  it names commit `23caaba2566263cd944735169076d37c9a1c3fa9` and boot-proof CI
  run `53169248269`, and release assets were unchanged. The `iso.yml` template
  update landed at commit
  `69af3e3eaba467844174e78725a6a1d4d6de32de`; its push triggered ISO run
  `53183395727`, which completed **cancelled** before any build or release
  update (assets unchanged: full ISO 1,992,196,096; lite ISO 1,549,041,664;
  Halcora.exe 65,877,912; SHA256SUMS 202 bytes). The Check run on that commit
  `53183395797` completed **success**. The remote `iso.yml` matches the local
  updated copy byte-for-byte (SHA-256
  `d55922e7a2f40b1d573270214b0b41402fbb93452c614c7b8e490bab0c126210`).
- Round 5 actions and evidence:
  - README `Used by` update landed at commit: `72339384927ae5e4c670b8b17c5a907cd1f4c00e`.
  - Kit revision before this STATE commit: `72339384927ae5e4c670b8b17c5a907cd1f4c00e`.
  - Final kit revision recorded here (head before this STATE commit): `72339384927ae5e4c670b8b17c5a907cd1f4c00e`.
  - Real CI run ID observed on the final head: `53189690121`
    (conclusion: `completed/success`).
  - Round 5 STATE commit: `dc43d0435e56099d27173f65c0a78e9e44e023ea`; push CI run
    `53197032091` (conclusion: `completed/success`).
  - Local checks observed: `bash tests/selftest.sh` passed (7 check groups); `python3 tests/test_qemu_boot.py` passed with 83 `ok:` checks; `python3 tests/test_qemu_install.py` passed with 51 `ok:` checks; all exit 0.

## Round 6 (2027-01-01)

- `README.md` Used by line now names the real adopters with the commit each
  adopted:
  `Used by: halcora at 452a2cd53f703cb81e698cb9960cc47063ae8575, linux-7.3.5-kernel at 13805b3f37ed79386331aeb994d9088fb5588adf.`
  README commit: `1629fd9c44fcbab5d5a2a51a889170c3509b09e0` (parent
  `dc43d0435e56099d27173f65c0a78e9e44e023ea`); push CI run `53207324161`
  (conclusion: `completed/success`).
- `ci.yml` commit `b3f5a974a3fda101ceac33e7cca80ad20192419b` added the `head`
  job, which checks out the repository and reports
  `kit head commit: $(git rev-parse HEAD)` alongside the existing `selftest`
  and `qemu-proof` jobs. Final kit head recorded here:
  `b3f5a974a3fda101ceac33e7cca80ad20192419b`; push CI run `53207738547`
  (conclusion: `completed/success`; jobs `selftest`, `head` and `qemu-proof`
  all success).

## Round 13 (2027-01-02)

- `.github/workflows/kit-check.yml` now resolves the caller's pinned ref and
  the newest os-kit tag (via `sort -V`). It fails on an unknown pinned tag and
  when the pinned major.minor line differs from the newest tag line; errors
  name both the pinned ref and the newest kit tag.
- `docs/UPGRADE.md` added with the exact three upgrade steps and the build
  check for adopters.
- Round 13 code commit: `20d4407deb844b3e7cf227662c97e6f8abe93316`.
- Green runs on that commit: CI `53249724210` success; `kit-check.yml` on
  `main` `53249819090` success.
- Failure proof runs on deleted test branch `test/kit-version-guard` at that
  commit: old pin `v0.1.0` run `53249834576` failure; unknown pin `v9.9.9` run
  `53249834831` failure.
- Round 13 closed with halcora still on `v0.2.0`; Round 14 cut `v0.3.0` and
  moved halcora onto it.

## Round 14 (2027-01-02)

- Cut annotated tag `v0.3.0` (tag object
  `b96f7b8a3cba92fe7a3b57b2f3e054eb4e0dd681`) on commit
  `0c99c544d748737e0be7df7aab0760e0707a12c1`, which holds the kit-check
  version guard, `docs/UPGRADE.md` and `TEMPLATE.md`. GitHub release `v0.3.0`
  (id `507263054`) has no assets. Tag-head CI run `53251306275` is green.
- Release notes list changes since `v0.2.0`, the exact three-line caller
  snippet, the head commit, the green CI run, and the note that the guard now
  fails an app stuck on an old tag line.
- Adopter moved to `v0.3.0`: halcora
  `e3eb8099d6c7673467cdd4006826b32311da6479` in `scripts/os-kit.sh`, the
  kit-check workflow and README.
  - halcora: Kit check `53254609688` green; Check `53254609235` green; pages
    `53254607551` green; ISO build/install/live-proof and prealpha release
    publish run `53254609138` green (release body `Built from
    e3eb8099d6c7673467cdd4006826b32311da6479`, full/lite ISOs and
    SHA256SUMS); release-sync guard `53258257225` green (`release-sync ok:
    repo=Ron-warrior/halcora mode=iso
    newest_main=e3eb8099d6c7673467cdd4006826b32311da6479 release=prealpha
    built_commit=e3eb8099d6c7673467cdd4006826b32311da6479 assets=4
    os_kit_pin=v0.3.0 newest_kit_tag=v0.3.0`).
  - Kit-check log shows `Uses:
    Ron-warrior/os-kit/.github/workflows/kit-check.yml@refs/tags/v0.3.0`,
    `pinned os-kit tag: v0.3.0`, and `os-kit checked out at
    0c99c544d748737e0be7df7aab0760e0707a12c1`.
- Guard bite proof: temporary branch `r14-guard-bite` in glint (android-kit
  adopter, commit `6cc9a76218a721301d46ff2894c63a7a4b3f7348`) set the pin back
  to `v0.2.0`; Kit check run `53254996644` failed with the version error
  (`pinned ref v0.2.0 is far behind newest kit tag v0.3.0 (pinned line v0.2,
  newest line v0.3); upgrade with docs/UPGRADE.md`). Branch deleted.
- Updated `docs/ADOPT.md`, `RELEASES.md` and this `STATE.md` for `v0.3.0`.

## Round 15 (2027-01-02)

- Added `tools/kit-upgrade.sh` (POSIX shell, no new dependencies): takes an
  app repo folder and target kit ref (newest tag by default), finds the pin
  in the pin file and pin script, rewrites the pin file, pin script default,
  kit-check caller ref, release-sync caller ref and README Kits line, prints
  a short diff, lists existing tags and refuses unknown targets, and supports
  `--check` (changes nothing, exits non-zero when behind) and `--help`.
  Covered in `tests/selftest.sh`.
- Added identical `docs/KITS-INDEX.md` (blob
  `2c064bc1f0616cdb10d166c9979c362f4ae86208`) and the README
  "One-command upgrade" section.
- Pass 1 commit `dda5445ecee943b2933535bbdb4092daabbd62e4`; CI run
  `53263192126` green.
- Proof on temporary branch `r15-upgrade-proof` in halcora (app main
  `e3eb8099d6c7673467cdd4006826b32311da6479` unchanged; rollback commit
  `5d027a21682414ce2081cf8fead06327f5ac90d1`, upgraded commit
  `13b2acf84d0e08674a1605550f08818958f4f68c` whose tree equals app main):
  `--check` exited 1 with `behind: .../halcora pins os-kit v0.2.0; target is
  v0.3.0`; upgrade exited 0 and diffed `scripts/os-kit.sh`,
  `.github/workflows/kit-check.yml` and `README.md`; `scripts/kit-pin.sh`
  printed `os-kit v0.3.0`; Kit check run `53264067547` green. Branch deleted.
  No new tag cut; newest tag remains `v0.3.0`.
- Updated `RELEASES.md` and this `STATE.md` for Round 15.

## Round 16 (2027-01-02)

- Cut annotated tag `v0.4.0` (tag object
  `4f9c9693c2c0401ba92c0fcf75e18c73b0dd3e02`) at head commit
  `a24ea8a95f78596e7408ee80bf534d7368e0df08`, which holds
  `tools/kit-upgrade.sh`, `docs/KITS-INDEX.md`, the README "One-command
  upgrade" section, `docs/UPGRADE.md` and the kit-check version guard. GitHub
  release `v0.4.0` (id `507349279`) has release notes for changes since
  `v0.3.0`, the three-line caller snippet, the tag head, the green CI run and
  the upgrade command. Tag-head CI run `53264883704` is green.
- Added `tools/kit-doctor.sh` (executable, POSIX shell): scans a folder of app
  checkouts, prints a table of app, pinned os-kit version, newest os-kit
  version, `behind` or `current`, and whether the pin script and both callers
  agree; `--check` exits non-zero when any app is behind or pin sources
  disagree. Covered in `tests/selftest.sh`; local `bash tests/selftest.sh`
  passes with `kit-doctor ok`.
- Halcora moved to `v0.4.0` with the kit tool itself from the exact `v0.4.0`
  checkout (`tools/kit-upgrade.sh`, log `work/r16/logs/halcora-os-kit.log`);
  no tool bug found. Main commit
  `46824e45457be5db192a5da981677d616313a616`; the tool diffed
  `scripts/os-kit.sh`, `.github/workflows/kit-check.yml` and `README.md`
  (3 files).
  - Kit check `53267019475` green; Check `53267019108` green.
  - Kit-check log shows `Uses:
    Ron-warrior/os-kit/.github/workflows/kit-check.yml@refs/tags/v0.4.0
    (4f9c9693c2c0401ba92c0fcf75e18c73b0dd3e02)`, `pinned os-kit tag:
    v0.4.0`, and `os-kit checked out at
    a24ea8a95f78596e7408ee80bf534d7368e0df08`.
  - The push changed `scripts/os-kit.sh`, so halcora's ISO workflow triggered
    on main (ISO build/publish run `53267019217`, publishing prealpha
    from `46824e45`). The first release-sync run `53267901772` failed with
    `release prealpha was built from e3eb809..., but main has newer ISO inputs
    in 46824e...: scripts/os-kit.sh` while the ISO rebuild was pending. After
    the ISO run published, release-sync guard run
    `53271555039` was green.
- Doctor proof on real app copies in `work/r16/doctor-proof/apps`:
  - All current: `halcora v0.4.0 v0.4.0 current yes`, exit 0; `--check`
    exit 0.
  - Rolled halcora back to `v0.3.0` with the tool
    (`work/r16/doctor-proof/os-kit-halcora-v030-upgrade.log`):
    `halcora v0.3.0 v0.4.0 behind yes`; `--check` exit 1.
  - Reverted halcora to `v0.4.0` with the tool
    (`work/r16/doctor-proof/os-kit-halcora-v040-revert.log`): all current,
    `--check` exit 0.
- Updated `docs/ADOPT.md`, `RELEASES.md`, `STATE.md` and `docs/KITS-INDEX.md`
  for `v0.4.0`.
