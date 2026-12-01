#!/usr/bin/env bash
set -euo pipefail

# Invoked by mklive after installing packages and copying the overlay.
root=${1:?missing live rootfs}
[[ $root == /* && $root != / && -d $root/var/db/xbps ]]
chroot "$root" usermod --password '!' root
touch "$root/etc/subuid" "$root/etc/subgid"
chroot "$root" useradd --create-home --shell /bin/bash --password '!' --groups audio,video,_seatd anon
for mapping in subuid subgid; do
    awk -F: '$1 == "anon" && $2 > 0 && $3 >= 65536 {found=1} END {exit !found}' "$root/etc/$mapping" ||
        { echo "Missing subordinate ID range for anon in /etc/$mapping." >&2; exit 1; }
done
printf 'void-live\n' > "$root/etc/hostname"
# Void shares the getty configuration between consoles. Only tty1 logs in.
cat >> "$root/etc/sv/agetty-tty1/conf" <<'GETTY'
if [ "$tty" = tty1 ]; then
    GETTY_ARGS="--noclear -a anon"
fi
GETTY
chmod 0440 "$root"/etc/sudoers.d/{ramusb-bridges,ramusb-ygg}
chroot "$root" visudo -cf /etc/sudoers
runlevel=$root/etc/runit/runsvdir/default
for service in sshd tor yggdrasil; do
    if [[ -L $runlevel/$service ]]; then unlink "$runlevel/$service"; fi
    [[ ! -e $runlevel/$service ]] || { echo "Unexpected active service: $service" >&2; exit 1; }
done
ln -s /etc/sv/ramusb-tor "$runlevel/ramusb-tor"
ln -s /etc/sv/ramusb-ygg "$runlevel/ramusb-ygg"
