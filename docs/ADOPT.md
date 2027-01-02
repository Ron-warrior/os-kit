# Adopt os-kit

os-kit gives an app repository one reusable check that fetches os-kit at a
tag or exact commit, verifies the checkout and runs the kit's real tests.

## Pin os-kit

Tag `v0.3.0` targets commit `0c99c544d748737e0be7df7aab0760e0707a12c1`.
Choose the tag for the workflow check or the full 40-character lowercase hex
commit your repository uses. For example, halcora's current pin is `v0.3.0`.

Put the same tag or commit in your repository's pin location (for example
`OS_KIT_REV` in `scripts/os-kit.sh`) and in the workflow input below.
Pin files: `scripts/os-kit.sh` (`OS_KIT_REV`) and `.github/workflows/kit-check.yml`.
Pin script: `scripts/kit-pin.sh`.

## New app template

Copy the four files from [TEMPLATE.md](TEMPLATE.md) and replace the named
placeholders.

## One-line workflow snippet

Call the reusable workflow at `v0.3.0` with a tag pin:

```yaml
uses: Ron-warrior/os-kit/.github/workflows/kit-check.yml@v0.3.0
with:
  kit_ref: v0.3.0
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
    uses: Ron-warrior/os-kit/.github/workflows/kit-check.yml@v0.3.0
    with:
      kit_ref: v0.3.0
      adopter_repo: Ron-warrior/your-repo
```

Inputs:

- `kit_ref`: version tag to check out and test, for example `v0.3.0`.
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
   fails loudly with `::error::` on a mismatch. It also fails when the pinned
   tag is on an older major.minor line than the newest kit tag or is unknown.
4. Runs:

```sh
bash tests/selftest.sh
python3 tests/test_qemu_boot.py
```

The job fails if the ref does not match or either test command fails.

## Upgrade the pin

1. Choose the new tag or commit and set `OS_KIT_REV` in `scripts/os-kit.sh` and `kit_ref` (or `kit_commit`) in the workflow to the same pin.
2. Set `kit_ref` (or `kit_commit`) in `.github/workflows/kit-check.yml` to the same pin.
3. Push and confirm the `Kit check` workflow is green.

| Kit | Version | Tag | Head commit |
| --- | --- | --- | --- |
| os-kit | 0.3.0 | `v0.3.0` | `0c99c544d748737e0be7df7aab0760e0707a12c1` |

| Adopter | Current pin | Kind |
| --- | --- | --- |
| halcora | `v0.3.0` | tag |
| linux-7.3.5-kernel | `13805b3f37ed79386331aeb994d9088fb5588adf` | commit |

halcora pins os-kit at `v0.3.0` in `scripts/os-kit.sh` and its kit-check workflow.
linux-7.3.5-kernel stays on its commit pin and is out of scope.

## Release sync guard

`.github/workflows/release-sync.yml` runs every six hours and on manual
`workflow_dispatch`. It calls the shared android-kit release guard in kit mode.
It fails when release tag `v0.3.0` no longer targets
`0c99c544d748737e0be7df7aab0760e0707a12c1`, when the tag target is not in
`main` history, or when `main` CI has a red check.

Read the failure from the `::error::release-sync:` lines in the job log or the
job summary. To fix a moved tag, restore `v0.3.0` to
`0c99c544d748737e0be7df7aab0760e0707a12c1`. To move the pin, update the pin
commit and the tag together, then update the adopter pins and docs.
