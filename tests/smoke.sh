#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export PYTHONDONTWRITEBYTECODE=1
for script in build.sh build/*.sh overlay/etc/rc.local overlay/usr/local/bin/ramusb tests/*.sh; do
    bash -O extglob -n "$script"
done
for script in overlay/etc/sv/*/run overlay/usr/local/bin/ramusb-open overlay/usr/local/bin/ramusb-session \
        overlay/etc/skel/.bash_profile overlay/usr/local/libexec/ramusb/install-packages; do
    sh -n "$script"
done
plan=$(bash build.sh --plan)
grep -Fxq 'init=runit' <<<"$plan"
grep -Fq 'rd.live.ram=1' <<<"$plan"
grep -Fxq 'xwayland disable' overlay/etc/sway/config
for mode in tor i2p ygg; do
    bash overlay/usr/local/bin/ramusb --plan "$mode" | grep -q "^$mode:"
done
if bash overlay/usr/local/bin/ramusb invalid >/dev/null 2>&1; then exit 1; fi
plan=$(bash build.sh --ygg-peer 'tls://peer.example:443' --ygg-peer 'wss://peer.example/ygg' --plan)
grep -Fxq 'ygg_peer_count=2' <<<"$plan"
for peer in 'not-a-peer' 'tls://peer.example' $'tls://peer.example:443\r\n'; do
    if bash build.sh --ygg-peer "$peer" --plan >/dev/null 2>&1; then exit 1; fi
done
python3 -B -m unittest discover -s tests -p 'test_*.py'
echo 'OK: scripts, build plan and runtime tests.'
