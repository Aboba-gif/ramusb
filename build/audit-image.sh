#!/usr/bin/env bash
# Check the actual boot hooks, user accounts and installed packages in the ISO.
set -euo pipefail
iso=${1:?missing image}
manifest=${2:?missing manifest output}
views=$(mktemp -d)
cleanup() {
    for view in root squash efi iso; do
        if mountpoint -q "$views/$view"; then umount "$views/$view"; fi
    done
    rm -f -- "$views/initrd.list"
    rmdir "$views"/{root,squash,efi,iso} "$views"
}
trap cleanup EXIT
mkdir "$views"/{iso,efi,squash,root}
mount -t iso9660 -o loop,ro "$iso" "$views/iso"
boot=$views/iso/boot
for path in vmlinuz initrd isolinux/{isolinux.bin,ldlinux.c32,vesamenu.c32} grub/grub.cfg; do
    [[ -s "$boot/$path" ]] || { echo "Missing ISO boot file: $path" >&2; exit 1; }
done
for config in "$boot/isolinux/isolinux.cfg" "$boot/grub/grub_void.cfg"; do
    grep -Fq 'rd.live.ram=1' "$config" || { echo "Missing RAM boot option in $config" >&2; exit 1; }
done
mount -t vfat -o loop,ro "$boot/grub/efiboot.img" "$views/efi"
for loader in BOOTX64.EFI BOOTIA32.EFI; do
    [[ -s "$views/efi/EFI/BOOT/$loader" ]] || { echo "Missing EFI loader: $loader" >&2; exit 1; }
done
umount "$views/efi"
mount -t squashfs -o loop,ro "$views/iso/LiveOS/squashfs.img" "$views/squash"
mount -o loop,ro,noload "$views/squash/LiveOS/rootfs.img" "$views/root"
lsinitrd "$views/iso/boot/initrd" > "$views/initrd.list"
grep -Eq '/hooks/pre-pivot/03-locale\.sh$' "$views/initrd.list" || {
    echo 'Missing Void live boot hooks in initramfs.' >&2; exit 1;
}
if grep -Eq '/hooks/pre-pivot/[0-9]+-adduser\.sh$' "$views/initrd.list"; then
    echo 'Initramfs still installs the default live passwords.' >&2
    exit 1
fi
for account in root anon; do
    if ! grep -q "^${account}:!:" "$views/root/etc/shadow"; then
        echo "Expected a locked password for $account." >&2
        exit 1
    fi
done
for path in etc/sudoers.d/99-void-live etc/polkit-1/rules.d/void-live.rules etc/runit/runsvdir/default/sshd \
        usr/bin/Xorg usr/libexec/Xorg usr/bin/Xwayland; do
    if [[ -e "$views/root/$path" || -L "$views/root/$path" ]]; then
        echo "Unexpected live image entry: $path" >&2; exit 1
    fi
done
if [[ -f "$views/root/etc/issue" ]] && grep -Eq '(root|anon):voidlinux' "$views/root/etc/issue"; then
    echo 'Login banner still advertises the stock live passwords.' >&2
    exit 1
fi
# Resolve absolute symlinks against the mounted guest filesystem.
executables=(
    /etc/rc.local /etc/sv/ramusb-{tor,ygg}/run
    /usr/bin/{bwrap,curl,dbus-run-session,fastfetch,firefox,foot,newgidmap,newuidmap}
    /usr/bin/{setpriv,sv,sway,swaynag,tor,unshare,xbps-install,xbps-rindex}
    /usr/local/bin/{ramusb,ramusb-fetch,ramusb-open,ramusb-pkg,ramusb-session}
    /usr/local/sbin/{ramusb-bridges,ramusb-ygg-peer}
    /usr/local/libexec/ramusb/{install-packages,lyrebird}
)
for executable in "${executables[@]}"; do
    chroot "$views/root" /usr/bin/test -x "$executable" || { echo "Missing $executable" >&2; exit 1; }
done
for account in tor _i2pd; do
    chroot "$views/root" getent -s files passwd "$account" >/dev/null
done
chroot "$views/root" getent -s files group _seatd >/dev/null
chroot "$views/root" /usr/bin/bwrap --help | grep -F -- '--overlay-src' >/dev/null || {
    echo 'The package environment needs bubblewrap overlay support.' >&2
    exit 1
}
xbps-query -r "$views/root" -l | awk '{print $1, $2}' | LC_ALL=C sort > "$manifest"
grep -q '^ii firefox-' "$manifest"
grep -q '^ii fastfetch-' "$manifest"
if grep -Eq '^.. (xorg-server(-xwayland)?|torbrowser-launcher)-[0-9]' "$manifest"; then
    echo 'Final image contains an excluded desktop package.' >&2
    exit 1
fi
