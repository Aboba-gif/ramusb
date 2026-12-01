"""Drive the installed Firefox in a disposable headless Sway session, without Internet."""
import json
import os
from pathlib import Path
import shutil
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time


class SocksFixture(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        if self.rfile.read(1) != b"\x05":
            return
        self.rfile.read(self.rfile.read(1)[0])
        self.wfile.write(b"\x05\x00")
        header = self.rfile.read(4)
        if header != b"\x05\x01\x00\x03":
            return
        name = self.rfile.read(self.rfile.read(1)[0])
        port = int.from_bytes(self.rfile.read(2), "big")
        if name != b"ramusb-browser.test" or port != 8080:
            self.wfile.write(b"\x05\x04\x00\x01" + bytes(6))
            return
        self.wfile.write(b"\x05\x00\x00\x01" + bytes(6))
        line = self.rfile.readline(1024)
        if not line.startswith(b"GET "):
            return
        path = line.split()[1]
        for _ in range(100):
            if self.rfile.readline(8192) in (b"", b"\r\n"):
                break
        if path == b"/first":
            body = b"""<title>loading</title><script>
                async function check(){
                    try {
                        const r = await fetch('/check', {cache: 'no-store'});
                        document.title = 'RAMUSB_TEST_' + await r.text();
                    } catch(e) { document.title = 'RAMUSB_TEST_offline'; }
                    setTimeout(check, 300);
                }
                check();
            </script>"""
        elif path == b"/check":
            body = self.server.phase.encode()
        else:
            self.wfile.write(b"HTTP/1.1 404 Not Found\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            return
        self.wfile.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nCache-Control: no-store\r\nConnection: close\r\n"
                         + b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)


def start_fixture(path, phase):
    server = socketserver.ThreadingUnixStreamServer(str(path), SocksFixture)
    server.daemon_threads = True
    server.phase = phase
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def windows(ipc):
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(2)
        client.connect(str(ipc))
        client.sendall(b"i3-ipc" + struct.pack("<II", 0, 4))
        with client.makefile("rb") as stream:
            assert stream.read(6) == b"i3-ipc"
            size, _ = struct.unpack("<II", stream.read(8))
            tree = json.loads(stream.read(size))
    def flatten(node):
        yield node
        for child in node["nodes"] + node["floating_nodes"]:
            yield from flatten(child)
    return [n["name"] for n in flatten(tree)
            if n.get("shell") == "xdg_shell" and (n.get("app_id") or "").lower() == "firefox"]


def wait_for(check, processes, reason, timeout=40):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        for p in processes:
            if p.poll() is not None:
                raise RuntimeError(f"{reason}: process {p.args[-1]} exited ({p.returncode})")
        result = check()
        if result:
            return result
        time.sleep(0.15)
    raise TimeoutError(reason)


def main():
    if len(sys.argv) != 3:
        sys.exit(f"Usage: {sys.argv[0]} /path/to/void-root /path/to/overlay/usr/local")
    guest = Path(sys.argv[1]).resolve()
    overlay = Path(sys.argv[2]).resolve()
    with tempfile.TemporaryDirectory(prefix="ramusb-firefox-") as work:
        work = Path(work)
        run = work / "runtime"
        proxy = work / "proxy"
        run.mkdir(mode=0o700)
        proxy.mkdir(mode=0o700)
        socket_path = proxy / "socks"
        sink = start_fixture(socket_path, "first")
        cfg = work / "sway.conf"
        cfg.write_text("xwayland disable\noutput * mode 1024x768\nseat seat0 fallback true\n")
        args = [shutil.which("bwrap"), "--die-with-parent", "--new-session", "--unshare-net",
                "--ro-bind", str(guest), "/", "--dev", "/dev", "--proc", "/proc",
                "--tmpfs", "/tmp", "--tmpfs", "/run", "--bind", str(run), "/run/desktop",
                "--ro-bind", str(proxy), "/run/ramusb-tor", "--ro-bind", str(overlay), "/usr/local",
                "--ro-bind", str(cfg), "/tmp/sway.conf", "--dir", "/tmp/browser-home", "--chdir", "/tmp",
                "--clearenv", "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin",
                "--setenv", "HOME", "/tmp/browser-home", "--setenv", "LANG", "C.UTF-8",
                "--setenv", "XDG_RUNTIME_DIR", "/run/desktop"]
        swayargs = ["--setenv", "WLR_BACKENDS", "headless", "--setenv", "WLR_RENDERER", "pixman",
                    "--setenv", "WLR_LIBINPUT_NO_DEVICES", "1", "--setenv", "WLR_HEADLESS_OUTPUTS", "1"]
        processes = []
        try:
            processes.append(subprocess.Popen(args + swayargs + ["sway", "-c", "/tmp/sway.conf"]))
            ipc = wait_for(lambda: next(run.glob("sway-ipc.*.sock"), None), processes, "Sway startup")
            display = next(p for p in run.glob("wayland-*") if p.is_socket())
            client = args + ["--setenv", "WAYLAND_DISPLAY", display.name]
            processes.append(subprocess.Popen(client + ["ramusb", "tor"]))
            wait_for(lambda: windows(ipc), processes, "native Firefox window")
            print("Firefox mapped a native Wayland xdg-shell window", flush=True)
            def open_test_page():
                url = "http://ramusb-browser.test:8080/first"
                subprocess.run(client + ["wtype", "-M", "ctrl", "-k", "l", "-m", "ctrl",
                                         "-s", "300", "-d", "20", url, "-s", "150", "-k", "Return"], check=True)
            def shown(title):
                return any(title in name for name in windows(ipc))
            time.sleep(1)
            open_test_page()
            wait_for(lambda: shown("RAMUSB_TEST_first"), processes, "render via SOCKS")
            print("Firefox sent a SOCKS5 domain request and rendered local HTTP response", flush=True)
            sink.shutdown()
            sink.server_close()
            socket_path.unlink()
            wait_for(lambda: shown("RAMUSB_TEST_offline"), processes, "Firefox error on Tor stop")
            assert not shown("RAMUSB_TEST_restarted")
            sink = start_fixture(socket_path, "restarted")
            wait_for(lambda: shown("RAMUSB_TEST_restarted"), processes, "render after SOCKS restart")
            print("Firefox rendered a new request through the replaced SOCKS socket", flush=True)
        finally:
            for process in reversed(processes):
                process.terminate()
            for process in reversed(processes):
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            sink.shutdown()
            sink.server_close()


if __name__ == "__main__":
    main()
