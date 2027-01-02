#!/bin/sh
# One-command upgrade for an app that pins os-kit.
set -eu

KIT=os-kit
KIT_REMOTE=${KIT_UPGRADE_REMOTE:-https://github.com/Ron-warrior/os-kit.git}

usage() {
    cat <<EOF
usage: tools/kit-upgrade.sh [--check] <app-repo> [target-tag]

Upgrade <app-repo> to a $KIT tag (newest tag by default).

It updates OS_KIT_REV in scripts/os-kit.sh, any pin default in
scripts/kit-pin.sh, workflow caller refs for $KIT and the README kit line,
then prints a short unified diff. It does not commit or push.

Options:
  --check     change nothing; exit 1 when the app is behind or out of sync
  -h, --help  show this help
EOF
}

die() {
    printf 'kit-upgrade: %s\n' "$*" >&2
    exit 1
}

replace_literal() {
    awk -v old="$3" -v new="$4" '
        function repl(line,   out, i) {
            out = ""
            while ((i = index(line, old)) > 0) {
                out = out substr(line, 1, i - 1) new
                line = substr(line, i + length(old))
            }
            return out line
        }
        { print repl($0) }
    ' "$1" > "$2"
}

check=0
app=""
target=""
while [ $# -gt 0 ]; do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --check)
            check=1
            ;;
        -*)
            die "unknown option: $1 (try --help)"
            ;;
        *)
            if [ -z "$app" ]; then
                app=$1
            elif [ -z "$target" ]; then
                target=$1
            else
                die "too many arguments (try --help)"
            fi
            ;;
    esac
    shift
done

[ -n "$app" ] || { usage >&2; exit 2; }
app=${app%/}
[ -d "$app" ] || die "app folder not found: $app"

raw_tags=$(git ls-remote --tags --refs "$KIT_REMOTE" 'refs/tags/v*' 2>/dev/null) ||
    die "cannot list tags from $KIT_REMOTE"
tags=$(printf '%s\n' "$raw_tags" |
    sed -n 's#.*refs/tags/##p' |
    grep -E '^v[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z]+)*$' |
    sort -V)
[ -n "$tags" ] || die "$KIT has no version tags at $KIT_REMOTE"
newest=$(printf '%s\n' "$tags" | tail -n 1)
if [ -z "$target" ]; then
    new=$newest
else
    new=$target
fi
tag_list=$(printf '%s\n' "$tags" | awk 'BEGIN { sep = "" } { printf "%s%s", sep, $0; sep = " " }')
if ! printf '%s\n' "$tags" | grep -qxF -e "$new"; then
    die "target tag $new does not exist in $KIT_REMOTE; existing tags: $tag_list"
fi

pinfile="$app/scripts/os-kit.sh"
[ -f "$pinfile" ] || die "missing pin file: scripts/os-kit.sh"
old=$(awk '
    /^OS_KIT_REV[[:space:]]*=/ {
        line = $0
        sub(/^OS_KIT_REV[[:space:]]*=[[:space:]]*/, "", line)
        sub(/[[:space:]]*#.*$/, "", line)
        print line
        exit
    }
' "$pinfile" | tr -d "\"'")
old=$(printf '%s\n' "$old" | tr -d '[:space:]')
[ -n "$old" ] || die "could not find OS_KIT_REV in scripts/os-kit.sh"

script="$app/scripts/kit-pin.sh"
[ -f "$script" ] || die "missing pin script: scripts/kit-pin.sh"
script_out=$(bash "$script" "$KIT" 2>/dev/null) ||
    script_out=$(bash "$script" 2>/dev/null) ||
    die "pin script scripts/kit-pin.sh failed"
script_old=$(printf '%s\n' "$script_out" | awk -v k="$KIT" '$1 == k { print $2; exit }')
[ -n "$script_old" ] || die "pin script scripts/kit-pin.sh did not print '$KIT <pin>'"
if [ "$script_old" != "$old" ]; then
    die "pin script reports $script_old but scripts/os-kit.sh has $old"
fi

tmpdir=$(mktemp -d "${TMPDIR:-/tmp}/kit-upgrade.XXXXXX")
trap 'rm -rf "$tmpdir"' EXIT HUP INT TERM
stage="$tmpdir/stage"
mkdir -p "$stage"
: > "$tmpdir/list"

stage_put() {
    _rel=$1
    mkdir -p "$stage/$(dirname "$_rel")"
    cat > "$stage/$_rel"
    printf '%s\n' "$_rel" >> "$tmpdir/list"
}

# Pin file: rewrite the old tag only on the OS_KIT_REV assignment line.
awk -v old="$old" -v new="$new" '
    function repl(line,   out, i) {
        out = ""
        while ((i = index(line, old)) > 0) {
            out = out substr(line, 1, i - 1) new
            line = substr(line, i + length(old))
        }
        return out line
    }
    /^OS_KIT_REV[[:space:]]*=/ { $0 = repl($0) }
    { print }
' "$pinfile" > "$tmpdir/pin"
stage_put "scripts/os-kit.sh" < "$tmpdir/pin"
if [ "$old" != "$new" ] && cmp -s "$pinfile" "$stage/scripts/os-kit.sh"; then
    die "could not rewrite OS_KIT_REV in scripts/os-kit.sh"
fi

# Pin script: rewrite a literal default pin when present.
if grep -qF "$old" "$script"; then
    replace_literal "$script" "$tmpdir/pinscript" "$old" "$new"
else
    cp "$script" "$tmpdir/pinscript"
fi
stage_put "scripts/kit-pin.sh" < "$tmpdir/pinscript"

# Workflow callers: only files that call this kit.
if [ -d "$app/.github/workflows" ]; then
    for wf in "$app/.github/workflows"/*.yml "$app/.github/workflows"/*.yaml; do
        [ -f "$wf" ] || continue
        rel=${wf#"$app"/}
        if grep -qF "Ron-warrior/$KIT/" "$wf"; then
            awk -v old="$old" -v new="$new" -v kit="$KIT" '
                function repl(line,   out, i) {
                    out = ""
                    while ((i = index(line, old)) > 0) {
                        out = out substr(line, 1, i - 1) new
                        line = substr(line, i + length(old))
                    }
                    return out line
                }
                {
                    line = $0
                    if ($0 ~ /^[[:space:]]*uses:/ &&
                        index($0, "Ron-warrior/" kit "/") > 0 &&
                        index($0, old) > 0) {
                        line = repl(line)
                    }
                    if ($0 ~ /^[[:space:]]*kit[_-]ref[[:space:]]*:/ &&
                        index($0, old) > 0) {
                        line = repl(line)
                    }
                    print line
                }
            ' "$wf" > "$tmpdir/wf"
        else
            cp "$wf" "$tmpdir/wf"
        fi
        stage_put "$rel" < "$tmpdir/wf"
    done
fi

# README: rewrite the pin inside any section whose heading names a kit.
readme="$app/README.md"
[ -f "$readme" ] || die "missing README.md"
readme_status=0
awk -v old="$old" -v new="$new" '
    function repl(line,   out, i) {
        out = ""
        while ((i = index(line, old)) > 0) {
            out = out substr(line, 1, i - 1) new
            line = substr(line, i + length(old))
        }
        return out line
    }
    BEGIN {
        in_kit = 0
        changed = 0
        seen = 0
    }
    /^#{1,6}[[:space:]]/ {
        heading = tolower($0)
        in_kit = (index(heading, "kit") > 0) ? 1 : 0
        print
        next
    }
    {
        line = $0
        if (in_kit && index(line, old) > 0) {
            line = repl(line)
            changed = 1
        }
        if (in_kit && index(line, new) > 0) {
            seen = 1
        }
        print line
    }
    END {
        if (!changed && !seen) {
            exit 3
        }
    }
' "$readme" > "$tmpdir/readme" || readme_status=$?
if [ "$readme_status" -ne 0 ]; then
    die "README.md has no kit section naming $KIT pin $old or $new"
fi
stage_put "README.md" < "$tmpdir/readme"

changed=0
while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    if ! cmp -s "$app/$rel" "$stage/$rel"; then
        changed=$((changed + 1))
    fi
done < "$tmpdir/list"

if [ "$check" -eq 1 ]; then
    if [ "$old" = "$new" ] && [ "$changed" -eq 0 ]; then
        printf 'ok: %s pins %s %s (up to date)\n' "$app" "$KIT" "$new"
        exit 0
    fi
    printf 'behind: %s pins %s %s; target is %s\n' "$app" "$KIT" "$old" "$new"
    while IFS= read -r rel; do
        [ -n "$rel" ] || continue
        if ! cmp -s "$app/$rel" "$stage/$rel"; then
            printf '  differs: %s\n' "$rel"
        fi
    done < "$tmpdir/list"
    exit 1
fi

if [ "$old" = "$new" ] && [ "$changed" -eq 0 ]; then
    printf 'up to date: %s pins %s %s; nothing to change\n' "$app" "$KIT" "$new"
    exit 0
fi

while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    if ! cmp -s "$app/$rel" "$stage/$rel"; then
        printf 'diff --git a/%s b/%s\n' "$rel" "$rel"
        diff_status=0
        diff -u --label "a/$rel" --label "b/$rel" "$app/$rel" "$stage/$rel" || diff_status=$?
        if [ "$diff_status" -gt 1 ]; then
            die "diff failed for $rel"
        fi
    fi
done < "$tmpdir/list"

while IFS= read -r rel; do
    [ -n "$rel" ] || continue
    if ! cmp -s "$app/$rel" "$stage/$rel"; then
        cat "$stage/$rel" > "$app/$rel"
    fi
done < "$tmpdir/list"

printf 'upgraded: %s %s %s -> %s (%s file(s) changed)\n' "$app" "$KIT" "$old" "$new" "$changed"
