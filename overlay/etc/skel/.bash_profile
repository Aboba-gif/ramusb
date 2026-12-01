if [ "$(tty 2>/dev/null)" = /dev/tty1 ]; then
    [ -f /run/ramusb-desktop-ready ] || exit 1
    exec /usr/local/bin/ramusb-session
fi
[ ! -r "$HOME/.bashrc" ] || . "$HOME/.bashrc"
