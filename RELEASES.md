# Releases

- Unreleased (Round 15, 2027-01-02) — Added `tools/kit-upgrade.sh` (one-command pin upgrade with `--check`), selftest coverage, identical `docs/KITS-INDEX.md`, and the README "One-command upgrade" section; newest tag stays `v0.3.0`. CI run `53263192126` green. Proof on temporary branch `r15-upgrade-proof` in halcora: upgrade from `v0.2.0` to `v0.3.0` rewritten files passed Kit check run `53264067547` green; branch deleted, app main unchanged.
- v0.3.0 — Annotated tag cut at `0c99c544d748737e0be7df7aab0760e0707a12c1` (tag object `b96f7b8a3cba92fe7a3b57b2f3e054eb4e0dd681`); includes the kit-check version guard (fails old or unknown pins), docs/UPGRADE.md and TEMPLATE.md; adopters moved to v0.3.0. CI run `53251306275` green.
- v0.2.0 — Tag pin support in kit-check, release sync guard, adopter pin table and docs.
- v0.1.0 — Initial QEMU boot/install, ISO, release-check and checksum tools with kit-check.
