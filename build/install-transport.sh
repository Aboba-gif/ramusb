#!/usr/bin/env bash
# Install just the client transport from the official x86_64 Tor Expert Bundle.
set -euo pipefail

[[ $# == 1 && $1 == /* ]] || { echo 'Expected an absolute staging path for lyrebird.' >&2; exit 2; }
destination=$1
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
version=16.0.3
filename=tor-expert-bundle-linux-x86_64-${version}.tar.gz
digest=a3fae0d3c263b81ba09e3446bd2af92bc9f8f6edf5bd8f16ab666c6140dc29f7
primary_key=EF6E286DDA85EA2A4BA7DE684E2C6E8793298290
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
if [[ -n ${RAMUSB_EXPERT_BUNDLE:-} ]]; then
    cp -- "$RAMUSB_EXPERT_BUNDLE" "$temp/$filename"
else
    downloaded=no
    for origin in https://dist.torproject.org/torbrowser https://archive.torproject.org/tor-package-archive/torbrowser; do
        if curl --proto '=https' --proto-redir '=https' --fail --silent --show-error --location \
                --connect-timeout 12 --max-time 240 --retry 1 "$origin/$version/$filename" -o "$temp/$filename"; then
            downloaded=yes
            break
        fi
    done
    if [[ $downloaded != yes ]]; then
        echo "Cannot download $filename. Set RAMUSB_EXPERT_BUNDLE to a local copy." >&2
        exit 1
    fi
fi
cd -- "$temp"
printf '%s  %s\n' "$digest" "$filename" | sha256sum --check --status || {
    echo "SHA-256 mismatch for $filename." >&2
    exit 1
}
gpgv --homedir "$temp" --keyring "$here/tor-developers.gpg" --status-fd 1 \
    "$here/tor-expert-$version.asc" "$filename" > "$temp/status"
awk -v key="$primary_key" '$2 == "VALIDSIG" && $NF == key {ok=1} END {exit !ok}' "$temp/status" || {
    echo 'Expected a signature by the Tor Browser Developers release key.' >&2
    exit 1
}
tar -xOzf "$filename" tor/pluggable_transports/lyrebird > "$temp/lyrebird"
test -s "$temp/lyrebird"
install -D -m 0755 "$temp/lyrebird" "$destination"
