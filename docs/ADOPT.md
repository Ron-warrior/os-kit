# Adopt os-kit

os-kit gives an app repository one reusable check that fetches os-kit at an
exact commit, verifies the commit SHA and runs the kit's real tests.

## Pin os-kit

Choose the full 40-character lowercase hex os-kit commit your repository uses.
For the code in this repository the current pin is:

```
452a2cd53f703cb81e698cb9960cc47063ae8575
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
      kit_commit: 452a2cd53f703cb81e698cb9960cc47063ae8575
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

1. Choose the new 40-character os-kit commit.
2. Update the pin in your repository (for example `OS_KIT_REV` in
   `scripts/os-kit.sh`) and the `kit_commit` input in your kit-check workflow.
3. Keep the `uses:` line on the released reusable workflow unless you also
   intend to change its version.
4. Commit the change and check that the Kit check run is green.
