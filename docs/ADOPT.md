# Adopt os-kit

os-kit gives an app repository one reusable check that fetches os-kit at a
tag or exact commit, verifies the checkout and runs the kit's real tests.

## Pin os-kit

Tag `v0.2.0` targets commit `a808da940ae4df0f5bf412649c2581de16a90ab7`.
Choose the tag for the workflow check or the full 40-character lowercase hex
commit your repository uses. For example, halcora's current pin is:

```
75cdf05edb06a0fb4a38471c016656ac819c59f3
```

Put a commit in your repository's existing pin location (for example
`OS_KIT_REV` in `scripts/os-kit.sh`) and in the workflow input below.
Pin files: `scripts/os-kit.sh` (`OS_KIT_REV`) and `.github/workflows/kit-check.yml`.
Pin script: `scripts/kit-pin.sh`.

## One-line workflow snippet

Call the reusable workflow at `v0.2.0` with a tag pin:

```yaml
uses: Ron-warrior/os-kit/.github/workflows/kit-check.yml@v0.2.0
with:
  kit_ref: v0.2.0
```

`adopter_repo` is optional; the workflow uses the caller repository when it is
omitted. Commit pins still work with `kit_commit: <40-character commit>`.

Add a short workflow file such as `.github/workflows/kit-check.yml`:

```yaml
name: Kit check

on:
  push:
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

jobs:
  kit-check:
    uses: Ron-warrior/os-kit/.github/workflows/kit-check.yml@v0.2.0
    with:
      kit_ref: v0.2.0
      adopter_repo: Ron-warrior/your-repo
```

Inputs:

- `kit_ref`: version tag to check out and test, for example `v0.2.0`.
- `kit_commit`: full 40-character lowercase hex commit (alternative to `kit_ref`).
- `adopter_repo`: adopter repository path (optional; defaults to the caller repo).

Set exactly one of `kit_ref` or `kit_commit`.

## What the check runs

The reusable workflow:

1. Checks that exactly one pin is set, that `kit_ref` is a version tag or
   `kit_commit` is a 40-character lowercase hex commit, and uses the caller
   repository if `adopter_repo` is empty.
2. Checks out `Ron-warrior/os-kit` at the tag or pinned commit.
3. Verifies that `git rev-parse HEAD` equals the tag target or `kit_commit` and
   fails loudly with `::error::` on a mismatch.
4. Runs:

```sh
bash tests/selftest.sh
python3 tests/test_qemu_boot.py
```

The job fails if the ref does not match or either test command fails.

## Upgrade the pin

1. Choose the new tag or commit and set `OS_KIT_REV` in `scripts/os-kit.sh` and `kit-ref` in the caller to the same commit when using a local pin.
2. Set `kit_ref` (or `kit_commit`) in `.github/workflows/kit-check.yml` to the same pin.
3. Push and confirm the `Kit check` workflow is green.

| Kit | Version | Tag | Head commit |
| --- | --- | --- | --- |
| os-kit | 0.2.0 | `v0.2.0` | `a808da940ae4df0f5bf412649c2581de16a90ab7` |

| Adopter | Current pin | Kind |
| --- | --- | --- |
| halcora | `75cdf05edb06a0fb4a38471c016656ac819c59f3` | commit |
| linux-7.3.5-kernel | `13805b3f37ed79386331aeb994d9088fb5588adf` | commit |

The linux-7.3.5-kernel pin was not verified by this chat because the kernel repo was out of scope. Adopters keep their current commit pins and can switch the workflow check to `kit_ref: v0.2.0` when ready.

## Release sync guard

`.github/workflows/release-sync.yml` runs every six hours and on manual
`workflow_dispatch`. It calls the shared android-kit release guard in kit mode.
It fails when release tag `v0.2.0` no longer targets
`a808da940ae4df0f5bf412649c2581de16a90ab7`, when the tag target is not in
`main` history, or when `main` CI has a red check.

Read the failure from the `::error::release-sync:` lines in the job log or the
job summary. To fix a moved tag, restore `v0.2.0` to
`a808da940ae4df0f5bf412649c2581de16a90ab7`. To move the pin, update the pin
commit and the tag together, then update the adopter pins and docs.
