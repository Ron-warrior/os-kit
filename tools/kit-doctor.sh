#!/bin/sh
# Report os-kit pins across a folder of app checkouts.
set -eu

KIT=os-kit
DEFAULT_REMOTE=https://github.com/Ron-warrior/os-kit.git
REMOTE=${KIT_DOCTOR_REMOTE:-${KIT_UPGRADE_REMOTE:-$DEFAULT_REMOTE}}

usage() {
    cat <<'EOF'
usage: tools/kit-doctor.sh [--check] <folder-of-apps>

Print a table of app, pinned os-kit version, newest os-kit version,
behind/current status, and whether scripts/kit-pin.sh and both callers
(Kit check and release-sync) agree.

Options:
  --check     change nothing; exit 1 when any app is behind or disagrees
  -h, --help  show this help and exit
EOF
}

die() { printf 'kit-doctor: %s\n' "$*" >&2; exit 1; }

check=0
folder=
while [ $# -gt 0 ]; do
    case "$1" in
        --check) check=1 ;;
        -h|--help) usage; exit 0 ;;
        --)
            shift
            while [ $# -gt 0 ]; do
                if [ -z "$folder" ]; then
                    folder=$1
                else
                    usage >&2
                    exit 2
                fi
                shift
            done
            break
            ;;
        -*) die "unknown option: $1 (try --help)" ;;
        *)
            if [ -z "$folder" ]; then
                folder=$1
            else
                usage >&2
                exit 2
            fi
            ;;
    esac
    shift
done

[ -n "$folder" ] || { usage >&2; exit 2; }
[ -d "$folder" ] || die "apps folder not found: $folder"
folder=${folder%/}
[ -n "$folder" ] || folder=/

raw=$(git ls-remote --tags --refs "$REMOTE" 'refs/tags/v*' 2>/dev/null) ||
    die "cannot list tags from $REMOTE"
tags=$(printf '%s\n' "$raw" |
    sed -n 's#.*refs/tags/##p' |
    grep -E '^v[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z]+)*$' |
    sort -V || true)
[ -n "$tags" ] || die "$KIT has no version tags at $REMOTE"
newest=$(printf '%s\n' "$tags" | tail -n 1)

# Print the pin reported by an app's scripts/kit-pin.sh, or fail.
pin_from_script() {
    _app=$1
    _script="$_app/scripts/kit-pin.sh"
    [ -f "$_script" ] || return 1
    _out=$(bash "$_script" "$KIT" 2>/dev/null) || _out=
    _pin=$(printf '%s\n' "$_out" | awk -v k="$KIT" '$1 == k { print $2; exit }')
    if [ -z "$_pin" ]; then
        _out=$(bash "$_script" 2>/dev/null) || _out=
        _pin=$(printf '%s\n' "$_out" | awk -v k="$KIT" '$1 == k { print $2; exit }')
    fi
    if [ -z "$_pin" ]; then
        _trimmed=$(printf '%s' "$_out" | tr -d '[:space:]')
        if [ -n "$_trimmed" ] &&
            printf '%s\n' "$_trimmed" |
            grep -Eq '^(v[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z]+)*|[0-9a-f]{40})$'; then
            _pin=$_trimmed
        fi
    fi
    [ -n "$_pin" ] || return 1
    printf '%s\n' "$_pin"
}

# Check one caller workflow: every uses ref for os-kit and every kit_ref /
# kit_commit input must match the wanted pin.
check_caller_file() {
    _file=$1
    _want=$2
    _need_uses=$3
    _need_input=$4
    [ -f "$_file" ] || return 1
    awk -v want="$_want" -v need_uses="$_need_uses" -v need_input="$_need_input" '
        function clean(s) {
            sub(/[[:space:]]*#.*/, "", s)
            gsub(/^[[:space:]]+/, "", s)
            gsub(/[[:space:]]+$/, "", s)
            gsub(/"/, "", s)
            return s
        }
        /^[[:space:]]*uses:[[:space:]]*Ron-warrior\/os-kit\// {
            uses_seen++
            line = $0
            sub(/^[[:space:]]*uses:[[:space:]]*/, "", line)
            line = clean(line)
            if (index(line, "@") == 0) {
                bad = 1
                next
            }
            ref = line
            sub(/^.*@/, "", ref)
            if (ref != want) bad = 1
        }
        /^[[:space:]]*kit[_-]ref[[:space:]]*:/ || /^[[:space:]]*kit_commit[[:space:]]*:/ {
            input_seen++
            line = $0
            sub(/^[[:space:]]*(kit[_-]ref|kit_commit)[[:space:]]*:[[:space:]]*/, "", line)
            line = clean(line)
            if (line != want) bad = 1
        }
        END {
            if (bad) exit 1
            if (need_uses && uses_seen == 0) exit 1
            if (need_input && input_seen == 0) exit 1
            exit 0
        }
    ' "$_file"
}

# The pin script, the pin file, and both kit callers must agree.
agrees() {
    _app=$1
    _pin=$2
    [ -n "$_pin" ] || return 1

    _pf="$_app/scripts/os-kit.sh"
    [ -f "$_pf" ] || return 1
    _file_raw=$(sed -n 's/^[[:space:]]*OS_KIT_REV[[:space:]]*=[[:space:]]*//p' "$_pf" | head -n 1)
    _file_raw=${_file_raw%%#*}
    _file_pin=$(printf '%s' "$_file_raw" | tr -d '[:space:]"' | tr -d "'")
    [ "$_file_pin" = "$_pin" ] || return 1

    check_caller_file "$_app/.github/workflows/kit-check.yml" "$_pin" 1 1 || return 1

    _rs="$_app/.github/workflows/release-sync.yml"
    [ -f "$_rs" ] || return 1
    if grep -Eq '^[[:space:]]*uses:[[:space:]]*Ron-warrior/os-kit/' "$_rs"; then
        check_caller_file "$_rs" "$_pin" 1 1 || return 1
    else
        # Custom inline guard (halcora style) must read the same pin file.
        grep -q 'scripts/os-kit.sh' "$_rs" || return 1
    fi

    for _wf in "$_app"/.github/workflows/*.yml "$_app"/.github/workflows/*.yaml; do
        [ -f "$_wf" ] || continue
        case "$_wf" in
            */kit-check.yml|*/release-sync.yml) continue ;;
        esac
        if grep -q 'Ron-warrior/os-kit' "$_wf" &&
            grep -Eq '^[[:space:]]*uses:[[:space:]]*Ron-warrior/os-kit/|^[[:space:]]*(kit[_-]ref|kit_commit)[[:space:]]*:' "$_wf"; then
            check_caller_file "$_wf" "$_pin" 0 0 || return 1
        fi
    done
    return 0
}

maxlen=3
app_count=0
for _d in "$folder"/*/; do
    [ -d "$_d" ] || continue
    _d=${_d%/}
    [ -f "$_d/scripts/os-kit.sh" ] && [ -f "$_d/scripts/kit-pin.sh" ] || continue
    _name=${_d##*/}
    _len=${#_name}
    [ "$_len" -gt "$maxlen" ] && maxlen=$_len
    app_count=$((app_count + 1))
done
[ "$app_count" -gt 0 ] || die "no app checkouts found in $folder"

printf '%-*s  %-10s  %-10s  %-8s  %s\n' "$maxlen" "APP" "PINNED" "NEWEST" "STATUS" "AGREE"

behind_count=0
disagree_count=0
for _d in "$folder"/*/; do
    [ -d "$_d" ] || continue
    _d=${_d%/}
    [ -f "$_d/scripts/os-kit.sh" ] && [ -f "$_d/scripts/kit-pin.sh" ] || continue
    _name=${_d##*/}

    _pin=$(pin_from_script "$_d" 2>/dev/null) || _pin=
    [ -n "$_pin" ] || _pin="?"
    if [ "$_pin" = "$newest" ]; then
        _status=current
    else
        _status=behind
    fi
    if [ "$_pin" = "?" ]; then
        _agree=no
    elif agrees "$_d" "$_pin"; then
        _agree=yes
    else
        _agree=no
    fi

    [ "$_status" = "behind" ] && behind_count=$((behind_count + 1))
    [ "$_agree" = "no" ] && disagree_count=$((disagree_count + 1))
    printf '%-*s  %-10s  %-10s  %-8s  %s\n' \
        "$maxlen" "$_name" "$_pin" "$newest" "$_status" "$_agree"
done

if [ "$check" -eq 1 ]; then
    if [ "$behind_count" -gt 0 ] || [ "$disagree_count" -gt 0 ]; then
        exit 1
    fi
fi
exit 0
