#!/usr/bin/env bash
# Exercise the vendored image builder without mounting anything or using sudo.
set -euo pipefail
export LC_ALL=C
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT

# generate_squashfs needs none of lib.sh's helpers on this unmounted fixture.
: > "$scratch/lib.sh"
mkdir -p "$scratch/host/usr/bin"
cat > "$scratch/host/usr/bin/mksquashfs" <<'SH'
#!/bin/sh
# Keep the real ext3 payload for inspection instead of compressing it.
exec cp -- "$1/LiveOS/rootfs.img" "$2"
SH
chmod +x "$scratch/host/usr/bin/mksquashfs"

# Refusing a build without a temporary directory must not fall back to /image.
mkdir "$scratch/no-space"
cat > "$scratch/no-space/lib.sh" <<'SH'
id() { echo 0; }
xbps-uhelper() { echo x86_64; }
register_binfmt() { :; }
mktemp() { echo 'no space for staging' >&2; return 1; }
mkdir() { touch attempted-mkdir; exit 1; }
SH
if (cd "$scratch/no-space" && bash "$project/build/mklive.sh" -a x86_64) >"$scratch/start.log" 2>&1; then
    echo 'Builder continued after mktemp failed.' >&2
    exit 1
fi
grep -Fq 'no space for staging' "$scratch/start.log"
[[ ! -e $scratch/no-space/attempted-mkdir ]]

make_image() (
    cd "$scratch"
    source "$project/build/mklive.sh"
    BUILDDIR=$1
    IMAGEDIR=$BUILDDIR/image
    ROOTFS=$IMAGEDIR/rootfs
    VOIDHOSTDIR=$scratch/host
    SQUASHFS_COMPRESSION=xz
    umount_pseudofs() { :; }
    die() { echo "$*" >&2; exit 1; }
    set +e  # The upstream entry point does not enable errexit.
    generate_squashfs
)

root=$scratch/good/image/rootfs
mkdir -p "$root"
truncate -s 12M "$root/sparse"
printf 'private\n' > "$root/.hidden"
printf 'contents\n' > "$root/tool"
chmod 0640 "$root/tool"
ln "$root/tool" "$root/hardlink"
ln -s tool "$root/symlink"
python3 -c 'import os, sys; os.setxattr(sys.argv[1], b"user.ramusb", b"preserved")' "$root/tool"
make_image "$scratch/good"
image=$scratch/good/image/LiveOS/squashfs.img
inspect() { debugfs -R "$1" "$image" 2>/dev/null; }

[[ $(inspect 'cat /.hidden') == private ]]
[[ $(inspect 'cat /tool') == contents ]]
stat=$(inspect 'stat /tool')
grep -Eq 'Mode: +0640' <<< "$stat"
inode=$(sed -nE 's/^Inode: ([0-9]+) .*/\1/p' <<< "$stat")
[[ -n $inode ]]
grep -Fq "Inode: $inode " <<< "$(inspect 'stat /hardlink')"
grep -Fq 'Fast link dest: "tool"' <<< "$(inspect 'stat /symlink')"
inspect "ea_get -f $scratch/attr /tool user.ramusb"
[[ $(cat "$scratch/attr") == preserved ]]

# A two-megabyte image with few inodes runs out while importing these files.
# Use a fixed inode ratio so the regression is independent of host defaults.
root=$scratch/full/image/rootfs
mkdir -p "$root"
truncate -s 512K "$root/data"
for n in {1..256}; do : > "$root/file-$n"; done
printf '[defaults]\n inode_ratio = 1048576\n' > "$scratch/mke2fs.conf"
if MKE2FS_CONFIG="$scratch/mke2fs.conf" make_image "$scratch/full" > "$scratch/error.log" 2>&1; then
    echo 'Image builder accepted a root filesystem that did not fit.' >&2
    exit 1
fi
if ! grep -qi 'allocate inode' "$scratch/error.log"; then
    cat "$scratch/error.log" >&2
    exit 1
fi
[[ ! -e $scratch/full/image/LiveOS/squashfs.img ]]
echo 'OK: ext3 contents, metadata, and abort before compression on a full image.'
