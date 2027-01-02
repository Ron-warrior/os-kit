# New app template

Copy these four files into a new app repository. Replace `<APP_REPO>` with the
repository in `OWNER/NAME` form (for example `Ron-warrior/MyApp`). Keep the kit
pin at `v0.2.0` everywhere. Push to `main` and confirm `Kit check` and
`Release sync guard` are green.

`Release sync guard` uses android-kit's app-mode guard, so the app must publish
an `.apk` release asset with commit, size and SHA-256 provenance. For apps that
publish other assets, use the same guard pattern with an appropriate release
check.

## 1. Pin file: `scripts/os-kit.sh`

```bash
#!/usr/bin/env bash
# Run a tool from the shared os-kit repository at a pinned tag or commit.
#
#   scripts/os-kit.sh iso-check.py image.iso --require-boot
#   scripts/os-kit.sh release-sums.sh write out
#   scripts/os-kit.sh release-check.sh out --require-boot
#
# The kit is cached under ~/.cache/os-kit/<pin> (override with OS_KIT_CACHE).
# For local testing set OS_KIT_DIR to a checkout of os-kit, or place one at
# .os-kit/ in the repository root; the pin is not checked there.
set -euo pipefail

OS_KIT_REPO="https://github.com/Ron-warrior/os-kit"
OS_KIT_REV="v0.2.0"

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)

die() {
    printf 'os-kit: %s\n' "$*" >&2
    exit 1
}

[ $# -ge 1 ] || die "usage: scripts/os-kit.sh <tool> [args...]"
tool=$1
shift
case "$tool" in
    release-sums.sh|release-check.sh|iso-check.py|qemu-boot.py|qemu-install.py) ;;
    *) die "unknown os-kit tool: $tool" ;;
esac

kit_dir=""
if [ -n "${OS_KIT_DIR:-}" ]; then
    kit_dir=$OS_KIT_DIR
elif [ -f "$ROOT/.os-kit/bin/$tool" ]; then
    kit_dir=$ROOT/.os-kit
else
    cache=${OS_KIT_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/os-kit}
    kit_dir=$cache/$OS_KIT_REV
    if [ ! -f "$kit_dir/bin/$tool" ]; then
        mkdir -p "$cache"
        tmp=$(mktemp -d "$cache/.fetch.XXXXXX")
        trap 'rm -rf "$tmp"' EXIT
        url="$OS_KIT_REPO/archive/$OS_KIT_REV.tar.gz"
        if command -v curl >/dev/null 2>&1; then
            curl -fsSL "$url" -o "$tmp/kit.tar.gz"
        elif command -v wget >/dev/null 2>&1; then
            wget -qO "$tmp/kit.tar.gz" "$url"
        else
            die "curl or wget is needed to fetch os-kit $OS_KIT_REV"
        fi
        mkdir -p "$tmp/extract"
        tar -xzf "$tmp/kit.tar.gz" -C "$tmp/extract" --strip-components=1
        rm -rf "$kit_dir"
        mkdir -p "$cache"
        mv "$tmp/extract" "$kit_dir"
        rm -rf "$tmp"
        trap - EXIT
    fi
fi

[ -f "$kit_dir/bin/$tool" ] || die "os-kit tool not found: $kit_dir/bin/$tool"

case "$tool" in
    *.sh) exec bash "$kit_dir/bin/$tool" "$@" ;;
    *.py) exec python3 "$kit_dir/bin/$tool" "$@" ;;
esac
```

## 2. Pin script: `scripts/kit-pin.sh`

```bash
#!/usr/bin/env bash
# Print the os-kit pin from scripts/os-kit.sh.
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
pin=$(sed -n 's/^OS_KIT_REV="\([^"]*\)"$/\1/p' "$root/scripts/os-kit.sh" | head -n 1)
if [ -z "$pin" ]; then
    echo "kit-pin: OS_KIT_REV not found in scripts/os-kit.sh" >&2
    exit 1
fi
if [[ ! "$pin" =~ ^v[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z]+)*$ && ! "$pin" =~ ^[0-9a-f]{40}$ ]]; then
    echo "kit-pin: bad os-kit pin: $pin" >&2
    exit 1
fi
printf 'os-kit %s\n' "$pin"
```

## 3. Kit-check caller: `.github/workflows/kit-check.yml`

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
      adopter_repo: <APP_REPO>
```

## 4. Release-sync caller: `.github/workflows/release-sync.yml`

```yaml
name: Release sync guard

on:
  schedule:
    - cron: "17 */6 * * *"
  workflow_dispatch:
    inputs:
      release_tag:
        description: Optional release tag to check instead of the newest release
        required: false
        default: ""

permissions:
  contents: read
  checks: read
  statuses: read

jobs:
  guard:
    uses: Ron-warrior/android-kit/.github/workflows/release-sync.yml@v0.2.0
    with:
      mode: app
      repo: <APP_REPO>
      release_tag: ${{ inputs.release_tag }}
      kit_ref: v0.2.0
```
