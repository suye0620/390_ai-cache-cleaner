#!/bin/sh
# Install a verified Prune release without sudo. PRUNE_VERSION accepts v2.1.0 or 2.1.0.
set -eu

fail() { printf '%s\n' "$*" >&2; exit 1; }
repo=${PRUNE_REPO:-yoyo-wu98/390_ai-cache-cleaner}
version=${PRUNE_VERSION:-latest}
case "$repo" in
    *[!A-Za-z0-9._/-]*|*/*/*|/*|*/|.*|*/.*) fail "Invalid PRUNE_REPO" ;;
    */*) ;;
    *) fail "Use PRUNE_REPO=owner/repo" ;;
esac
base="https://github.com/$repo/releases"
case "$version" in
    latest) base="$base/latest/download" ;;
    *[!A-Za-z0-9._-]*) fail "Invalid PRUNE_VERSION" ;;
    *) base="$base/download/v${version#v}" ;;
esac

tmp=$(mktemp -d "${TMPDIR:-/tmp}/prune.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
download() {
    curl -fsSL --proto '=https' --proto-redir '=https' -o "$tmp/$1" "$base/$1"
}
download SHA256SUMS.txt
sums="$tmp/SHA256SUMS.txt"
if command -v uv >/dev/null 2>&1 || command -v pipx >/dev/null 2>&1; then
    asset=$(awk '$2 ~ /^prune_ai-[0-9][A-Za-z0-9._+]*-py3-none-any\.whl$/ {print $2}' "$sums")
    [ -n "$asset" ] || fail "No Prune wheel in this release"
else
    case "$(uname -m)" in
        arm64|aarch64) arch=arm64 ;;
        x86_64|amd64) arch=x64 ;;
        *) fail "Unsupported architecture; install uv or pipx first" ;;
    esac
    case "$(uname -s)" in
        Darwin) asset="Prune-macos-$arch.zip" ;;
        Linux) asset="Prune-linux-$arch.tar.gz" ;;
        *) fail "Unsupported platform; install uv or pipx first" ;;
    esac
fi

expected=$(awk -v name="$asset" '$2 == name {print $1}' "$sums")
[ "${#expected}" = 64 ] || fail "Missing or ambiguous checksum for $asset"
download "$asset"
if command -v sha256sum >/dev/null 2>&1; then
    actual=$(sha256sum "$tmp/$asset")
else
    actual=$(shasum -a 256 "$tmp/$asset")
fi
[ "${actual%% *}" = "$expected" ] || fail "SHA256 mismatch for $asset"

bin="$HOME/.local/bin"
case "$asset" in
    *.whl)
        if command -v uv >/dev/null 2>&1; then
            uv tool install "$tmp/$asset"
        else
            pipx install "$tmp/$asset"
        fi ;;
    *.tar.gz)
        tar -xzf "$tmp/$asset" -C "$tmp" prune mark.svg prune.desktop install-desktop.sh
        sh "$tmp/install-desktop.sh" ;;
    *.zip)
        apps=/Applications
        [ -w "$apps" ] || apps="$HOME/Applications"
        mkdir -p "$apps" "$bin"
        for path in "$apps/Prune.app" "$bin/prune"; do
            if [ -e "$path" ] || [ -L "$path" ]; then fail "Already exists: $path"; fi
        done
        ditto -x -k "$tmp/$asset" "$tmp"
        mv "$tmp/Prune.app" "$apps/"
        ln -s "$apps/Prune.app/Contents/MacOS/Prune" "$bin/prune" ;;
esac
printf 'Ensure %s is on PATH.\n' "$bin"
printf '%s\n' 'prune         Visual UI' 'prune --demo  Safe Demo' 'prune --mcp   MCP Server'
