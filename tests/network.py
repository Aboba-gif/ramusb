"""Run the browser launcher against local sockets in disposable Linux namespaces."""

import os
from contextlib import ExitStack
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile


TESTS = Path(__file__).resolve().parent
OVERLAY = TESTS.parent / "overlay/usr/local"


def listener(family, address):
    server = socket.socket(family, socket.SOCK_STREAM)
    server.bind(address)
    server.listen()
    server.settimeout(15)
    return server


def sandbox(bwrap, binaries, desktop, proxy):
    # Preserve the installed libraries and tools. Replace Firefox with the probe.
    args = [bwrap, "--die-with-parent", "--ro-bind", "/", "/", "--dev", "/dev",
            "--proc", "/proc", "--tmpfs", "/usr"]
    for entry in Path("/usr").iterdir():
        if entry.name in {"bin", "local"}:
            continue
        if entry.is_symlink():
            args += ["--symlink", os.readlink(entry), str(entry)]
        else:
            args += ["--ro-bind", str(entry), str(entry)]
    for name in ("sh", "bash", "cat", "bwrap", "id", "stat", "mkdir", "cp", "rm", "mktemp", "python3"):
        absolute = Path(shutil.which(name)).resolve()
        target = absolute
        if absolute.parent == Path("/usr/bin").resolve():
            target = Path("/usr/ramusb-test-bin") / absolute.name
        (binaries / name).symlink_to(target)
    args += ["--ro-bind", "/usr/bin", "/usr/ramusb-test-bin",
             "--ro-bind", str(binaries), "/usr/bin", "--ro-bind", str(OVERLAY), "/usr/local",
             "--tmpfs", "/run", "--bind", str(desktop), "/run/desktop",
             "--ro-bind", str(proxy), "/run/ramusb-tor",
             "--setenv", "XDG_RUNTIME_DIR", "/run/desktop", "--setenv", "WAYLAND_DISPLAY", "wayland-0",
             "--setenv", "DISPLAY", ":93", "--setenv", "SWAYSOCK", "/run/desktop/sway-ipc-test.sock",
             "--setenv", "DBUS_SESSION_BUS_ADDRESS", "unix:path=/run/dbus/system_bus_socket"]
    return args + ["/bin/bash", "/usr/local/bin/ramusb"]


def handshake(server):
    with server.accept()[0] as client:
        client.settimeout(15)
        assert client.recv(3, socket.MSG_WAITALL) == b"\x05\x01\x00"
        client.sendall(b"\x05\x00")


def expect_line(stream, expected):
    line = stream.readline()
    assert line == expected, line.decode(errors="replace")


def check_profile(launcher, mode, display, socks_path):
    with ExitStack() as resources:
        if mode == "tor":
            socks = resources.enter_context(listener(socket.AF_UNIX, str(socks_path)))
        process = resources.enter_context(subprocess.Popen(launcher + [mode]))
        try:
            with display.accept()[0] as ui, ui.makefile("rb") as reply:
                ui.settimeout(15)
                if mode == "tor":
                    handshake(socks)
                    expect_line(reply, b"down\n")
                    socks.close()
                    socks_path.unlink()
                    ui.sendall(b"D")
                    expect_line(reply, b"up\n")
                    with listener(socket.AF_UNIX, str(socks_path)) as socks:
                        ui.sendall(b"U")
                        handshake(socks)
                expect_line(reply, b"ok\n")
            assert process.wait(timeout=10) == 0
        finally:
            if process.poll() is None:
                process.kill()


def run(bwrap, root):
    desktop, proxy, binaries = (root / name for name in ("desktop", "tor", "bin"))
    for directory in (desktop, proxy, binaries):
        directory.mkdir(mode=0o700)
    probe = binaries / "firefox"
    shutil.copyfile(TESTS / "fixtures/firefox_probe.py", probe)
    probe.chmod(0o755)
    launcher = sandbox(bwrap, binaries, desktop, proxy)
    socks_path = proxy / "socks"

    with (listener(socket.AF_UNIX, str(desktop / "wayland-0")) as display,
          listener(socket.AF_UNIX, str(desktop / "sway-ipc-test.sock")),
          listener(socket.AF_INET, ("127.0.0.1", 0)) as ipv4,
          listener(socket.AF_INET6, ("::1", 0)) as ipv6):
        (binaries / "test-ports").write_text(f"{ipv4.getsockname()[1]} {ipv6.getsockname()[1]}")
        for mode in ("tor", "i2p", "ygg"):
            check_profile(launcher, mode, display, socks_path)
            assert not list(desktop.glob("ramusb-*")), "host profile was retained"
        socks_path.unlink()
        assert subprocess.run(launcher + ["tor"], timeout=10).returncode != 0, "missing Tor started Firefox"
        with listener(socket.AF_UNIX, str(socks_path)):
            refused = binaries / "bwrap"
            refused.unlink()
            refused.write_text("#!/bin/sh\nexit 91\n")
            refused.chmod(0o755)
            assert subprocess.run(launcher + ["tor"], timeout=10).returncode == 91, "sandbox failure was ignored"


if __name__ == "__main__":
    bwrap = shutil.which("bwrap")
    if not bwrap or os.getuid() == 0:
        sys.exit("run as a regular Linux user with bubblewrap installed")
    with tempfile.TemporaryDirectory(prefix="ramusb-test-") as temp:
        run(bwrap, Path(temp))
    print("OK: all profiles, Wayland, Tor socket restart, IPv4/IPv6 and unavailable sandbox")
