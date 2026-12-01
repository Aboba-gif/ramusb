#!/usr/bin/python3
"""Inspect the environment passed to Firefox by the launcher under test."""

import errno
import os
from pathlib import Path
import socket
import sys
import traceback


def check_no_direct_route():
    port4, port6 = map(int, Path("/usr/bin/test-ports").read_text().split())
    for family, address in [(socket.AF_INET, ("127.0.0.1", port4)),
                            (socket.AF_INET6, ("::1", port6))]:
        with socket.socket(family) as client:
            assert client.connect_ex(address) in (errno.ECONNREFUSED, errno.ENETUNREACH)
    for family, address in [(socket.AF_INET, ("192.0.2.1", 53)),
                            (socket.AF_INET6, ("2001:db8::1", 53))]:
        with socket.socket(family, socket.SOCK_DGRAM) as client:
            assert client.connect_ex(address) in (errno.ENETUNREACH, errno.EHOSTUNREACH)


def socks_handshake():
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(10)
        client.connect("/run/ramusb-tor/socks")
        client.sendall(b"\x05\x01\x00")
        assert client.recv(2, socket.MSG_WAITALL) == b"\x05\x00"


def check_tor(ui, runtime, profile, prefs):
    assert 'network.proxy.socks5_remote_dns", true' in prefs
    assert "SWAYSOCK" not in os.environ and "DBUS_SESSION_BUS_ADDRESS" not in os.environ
    for path in (runtime / "sway-ipc-test.sock", Path("/run/dbus"), Path("/var/run/nscd/socket"),
                 Path("/tmp/.X11-unix"), Path("/run/user")):
        assert not path.exists(), path
    assert {name for _, name in socket.if_nameindex()} == {"lo"}
    assert profile == Path("/home/browser/profile")
    check_no_direct_route()
    socks_handshake()

    ui.sendall(b"down\n")
    assert ui.recv(1) == b"D"
    try:
        socks_handshake()
    except (ConnectionRefusedError, FileNotFoundError):
        pass
    else:
        raise AssertionError("proxy available after simulated stop")
    check_no_direct_route()

    ui.sendall(b"up\n")
    assert ui.recv(1) == b"U"
    socks_handshake()


def check_browser(ui, runtime):
    assert os.environ["GDK_BACKEND"] == "wayland"
    assert os.environ["MOZ_ENABLE_WAYLAND"] == "1" and "DISPLAY" not in os.environ
    assert sys.argv[1:3] == ["--no-remote", "--profile"] and sys.argv[4:] == ["about:blank"]
    profile = Path(sys.argv[3])
    prefs = (profile / "user.js").read_text()
    if "file:///run/ramusb-tor/socks" in prefs:
        check_tor(ui, runtime, profile, prefs)
    elif profile.name.startswith("ramusb-i2p."):
        assert 'network.proxy.http_port", 4444' in prefs and "127.0.0.1" in prefs
    elif profile.name.startswith("ramusb-ygg."):
        assert 'network.proxy.type", 0' in prefs
    else:
        raise AssertionError(f"unexpected profile {profile}")


if __name__ == "__main__":
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    with socket.socket(socket.AF_UNIX) as ui:
        ui.settimeout(15)
        ui.connect(str(runtime / os.environ["WAYLAND_DISPLAY"]))
        try:
            check_browser(ui, runtime)
        except Exception:
            ui.sendall(traceback.format_exc().encode())
            raise
        ui.sendall(b"ok\n")
