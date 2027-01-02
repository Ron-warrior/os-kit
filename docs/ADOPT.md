# Adopt os-kit

os-kit gives an app repository one reusable check that fetches os-kit at an
exact commit, verifies the commit SHA and runs the kit's real tests.

## Pin os-kit

Choose the full 40-character lowercase hex os-kit commit your repository uses.
For example, halcora's current pin is:

```
75cdf05edb06a0fb4a38471c016656ac819c59f3
```

Put this commit in your repository's existing pin location (for example
`OS_KIT_REV` in `scripts/os-kit.sh`) and in the workflow input below.

## One-line workflow snippet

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
    uses: Ron-warrior/os-kit/.github/workflows/kit-check.yml@v0.1.0
    with:
      kit_commit: 75cdf05edb06a0fb4a38471c016656ac819c59f3
      adopter_repo: Ron-warrior/your-repo
```

The reusable workflow takes two inputs:

- `kit_commit`: the 40-character commit of os-kit to check out and test.
- `adopter_repo`: the adopter repository path, for example `Ron-warrior/halcora`.

The `uses:` line calls the reusable workflow from the versioned `v0.1.0`
release. `kit_commit` selects the os-kit code that is checked out and tested.

## What the check runs

The reusable workflow:

1. Checks that `adopter_repo` is not empty and `kit_commit` is a 40-character
   lowercase hex commit.
2. Checks out `Ron-warrior/os-kit` at `kit_commit`.
3. Verifies that `git rev-parse HEAD` equals `kit_commit` and fails loudly with
   `::error::` on a mismatch.
4. Runs:

```sh
bash tests/selftest.sh
python3 tests/test_qemu_boot.py
```

The job fails if the SHA does not match or either test command fails.

## Upgrade the pin

1. Choose the new 40-character os-kit commit and set `OS_KIT_REV` in `scripts/os-kit.sh` to it.
2. Set `kit_commit` in `.github/workflows/kit-check.yml` to the same commit.
3. Push and confirm the `Kit check` workflow is green.

| Adopter | Current pin |
| --- | --- |
| halcora | `75cdf05edb06a0fb4a38471c016656ac819c59f3` |
| linux-7.3.5-kernel | `13805b3f37ed79386331aeb994d9088fb5588adf` |

The linux-7.3.5-kernel pin was not verified by this chat because the kernel repo was out of scope.

## Release sync guard

`.github/workflows/release-sync.yml` runs every six hours and on manual
`workflow_dispatch`. It calls the shared android-kit release guard in kit mode.
It fails when release tag `v0.1.0` no longer targets the kit-check pin
`75cdf05edb06a0fb4a38471c016656ac819c59f3`, when the pin is not in `main`
history, or when `main` CI has a red check.

Read the failure from the `::error::release-sync:` lines in the job log or the
job summary. To fix a moved tag, restore `v0.1.0` to the pinned commit. To move
the pin, update the pin commit and the tag together, then update the adopter
`kit_commit` values and docs.
