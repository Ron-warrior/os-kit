# Upgrade an app to a new os-kit tag

A kit pin is one tag everywhere. `kit-check` fails when the pinned tag is
unknown, or when it is on an older major.minor line than the newest kit tag.

## One-command upgrade

From an os-kit checkout, one command updates the pin file, the pin script
default when present, the workflow caller refs and the README kit line:

```sh
tools/kit-upgrade.sh <app-repo>            # newest tag
tools/kit-upgrade.sh --check <app-repo>    # report only, changes nothing
tools/kit-upgrade.sh <app-repo> <target-tag>
```

It prints a unified diff and does not commit or push. An unknown target tag
fails and lists the existing tags. The manual steps below remain the reference.

## Three steps

1. Set `OS_KIT_REV` in `scripts/os-kit.sh` to the new tag, for example
   `OS_KIT_REV="v0.2.0"`. Run `bash scripts/kit-pin.sh`; it must print
   `os-kit <new tag>`.
2. Set the same tag in `.github/workflows/kit-check.yml`:
   `uses: Ron-warrior/os-kit/.github/workflows/kit-check.yml@<new tag>`
   and `kit_ref: <new tag>`. Set the same tag in
   `.github/workflows/release-sync.yml` where it pins a kit ref.
3. Commit on a branch, push, and open a pull request. Confirm `Kit check`,
   `Release sync guard`, and the app ISO build workflow are green.

## Check the app still builds after the move

Halcora builds from `iso/build.sh` in the Arch container, then runs the real
install and live-boot proof jobs. The `ISO` workflow on the new commit is the
full build check. The build and proof log must name the new kit tag (or its
commit) and the checked-out app commit. If `kit-check` says the pin is unknown
or far behind the newest kit tag, fix the pin. Do not bypass the check.
