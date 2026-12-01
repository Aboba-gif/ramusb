#!/usr/bin/env bash
set -euo pipefail

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
packages=(sway seatd foot fastfetch mesa-dri firefox dejavu-fonts-ttf dbus dhcpcd
          tor i2pd yggdrasil yggdrasilctl python3 bubblewrap iproute2 jq sudo curl)
services=(dbus dhcpcd seatd i2pd)
boot_args='rd.live.ram=1 rd.overlay=1 noresume'
builder_commit=92e580a90a5e806649f95b772650f03a598c9f35
excluded=(xorg-server xorg-server-xwayland)
peers=()

usage() {
    echo 'Usage: bash build.sh [--ygg-peer URI]... {--plan | /path/to/void-mklive}'
}

while [[ ${1:-} == --ygg-peer ]]; do
    if [[ $# -lt 2 ]]; then
        echo 'Expected --ygg-peer followed by a network peer URI.' >&2
        exit 2
    fi
    peers+=("$2")
    shift 2
done
if (( ${#peers[@]} )); then
    python3 -I "$project/overlay/usr/local/sbin/ramusb-ygg-peer" --check "${peers[@]}" || exit 2
fi
if [[ $# != 1 ]]; then usage >&2; exit 2; fi
if [[ $1 == --help || $1 == -h ]]; then usage; exit 0; fi
if [[ $1 == --plan ]]; then
    printf 'architecture=x86_64 (glibc)\ninit=runit\nkernel_arguments=%s\n' "$boot_args"
    printf 'packages=%s\nexclude=%s\nservices=%s ramusb-tor ramusb-ygg\n' \
        "${packages[*]}" "${excluded[*]}" "${services[*]}"
    printf 'transport=lyrebird (pinned Tor Expert Bundle)\n'
    printf 'desktop=sway (native Wayland, Xwayland disabled)\nygg_peer_count=%d\n' "${#peers[@]}"
    exit 0
fi
checkout=$1
# Older build commands passed the upstream script instead of its repository.
if [[ ${checkout##*/} == mklive.sh && -f $checkout ]]; then
    checkout=$(dirname -- "$(realpath -- "$checkout")")
fi
if [[ ! -d $checkout ]]; then usage >&2; exit 2; fi
checkout=$(realpath -- "$checkout")
if [[ $EUID != 0 || ! -r /etc/os-release ]] || ! grep -Eq '^ID="?void"?$' /etc/os-release ||
        [[ $(uname -m) != x86_64 || $(xbps-uhelper arch) != x86_64 ]]; then
    echo 'Build in a Void Linux x86_64 glibc VM as root.' >&2
    exit 1
fi

command -v lsinitrd >/dev/null || { echo 'Install dracut on the build machine.' >&2; exit 1; }
output=$(mktemp -d -- "$project/ramusb-build.XXXXXXXX")
work=$output/work
cleanup() {
    rm -rf --one-file-system -- "$work"
    rmdir --ignore-fail-on-non-empty -- "$output"
}
trap cleanup EXIT
builder_dir=$work/void-mklive
install -d -m 0700 "$work"
mkdir "$builder_dir"
# Use the pinned keys and boot files. RAM USB supplies its own accounts and login policy.
git --no-replace-objects -c safe.directory="$checkout" -C "$checkout" archive "$builder_commit" -- \
    lib.sh version keys data/splash.png grub isolinux dracut/vmklive dracut/autoinstaller \
    ':(exclude)dracut/vmklive/adduser.sh' |
    tar -x -C "$builder_dir"
overlay=$work/overlay
mkdir -p "$overlay"
cp -R -- "$project/overlay/." "$overlay/"
if (( ${#peers[@]} )); then
    install -d -m 0755 "$overlay/etc/ramusb"
    printf '%s\n' "${peers[@]}" > "$overlay/etc/ramusb/ygg-peers"
    chmod 0644 "$overlay/etc/ramusb/ygg-peers"
fi

# Normalize exported Windows/ZIP modes and owners before copying into the live system.
chown -R 0:0 "$overlay"
find "$overlay" -type d -exec chmod 0755 {} +
find "$overlay" -type f -exec chmod 0644 {} +
chmod 0755 "$overlay"/{etc/rc.local,etc/sv/*/run,usr/local/bin/*,usr/local/sbin/*,usr/local/libexec/ramusb/*}
bash "$project/build/install-transport.sh" "$overlay/usr/local/libexec/ramusb/lyrebird"
install -m 0755 "$project/build/postsetup.sh" "$work/postsetup"
iso=$work/ramusb-x86_64.iso
# mklive loads lib.sh, keys and its dracut modules relative to the current directory.
(
    cd -- "$builder_dir"
    unshare --mount --propagation private bash "$project/build/mklive.sh" \
        -a x86_64 -T RAM-USB -C "$boot_args" -I "$overlay" \
        -S "${services[*]}" -p "${packages[*]}" -g "${excluded[*]}" \
        -x "$work/postsetup" -o "$iso" </dev/null
)
test -s "$iso"
unshare --mount --propagation private bash "$project/build/audit-image.sh" "$iso" "$work/packages.txt"
{
    printf 'void-mklive.commit=%s\n' "$builder_commit"
    printf 'omitted_hook=dracut/vmklive/adduser.sh\n'
    printf 'builder.sha256=%s\n' "$(sha256sum "$project/build/mklive.sh" | cut -d ' ' -f1)"
} > "$work/builder.txt"
(cd "$work" && sha256sum ramusb-x86_64.iso > ramusb-x86_64.iso.sha256)
mv -- "$work"/{packages.txt,builder.txt,ramusb-x86_64.iso.sha256} "$output/"
mv -- "$iso" "$output/"
chmod 0755 "$output"
printf 'ISO %s\n' "$output/ramusb-x86_64.iso"
cat "$output/ramusb-x86_64.iso.sha256"
