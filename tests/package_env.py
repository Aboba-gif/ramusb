#!/usr/bin/env python3
"""Offline integration check using a real Void root and previously verified packages."""
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


def main():
    if len(sys.argv) < 5 or os.getuid() == 0:
        sys.exit("Run as a regular Linux user: package_env.py VOID_ROOT CACHE PACKAGE COMMAND [ARG...]")
    live, cache = map(Path, sys.argv[1:3])
    package, argv = sys.argv[3], sys.argv[4:]
    namespace = runpy.run_path(str(Path(__file__).resolve().parents[1] / "overlay/usr/local/bin/ramusb-pkg"))
    # Use the actual distribution files from the supplied root with the host kernel.
    namespace["initialize"].__globals__["LIVE"] = live.resolve()
    with tempfile.TemporaryDirectory(dir="/dev/shm", prefix="ramusb-pkg-test-") as scratch:
        state = Path(scratch) / "state"
        state.mkdir()
        try:
            namespace["initialize"](state)
            namespace["install_cached"](state, [], package, cache.resolve())
            manifest = state / "layers"
            saved = manifest.read_bytes()
            layers = manifest.read_text().splitlines()
            namespace["install_cached"](state, layers, package, cache.resolve())
            if saved != manifest.read_bytes():
                sys.exit("installing the same version twice added an unnecessary layer")
            child = os.fork()
            if child == 0:
                try:
                    namespace["run"](state, layers, ["/bin/sh", "-ec",
                        'test "$(id -u)" -ne 0; grep -Eq "^CapEff:[[:space:]]+0+$" /proc/self/status; '
                        'test -w "$HOME"; test ! -e /run/ramusb-tor/socks; exec "$@"', "check", *argv])
                finally:
                    os._exit(1)
            if os.waitstatus_to_exitcode(os.waitpid(child, 0)[1]) != 0:
                sys.exit("installed command or privilege checks failed")
            try:
                namespace["install_cached"](state, layers, "ramusb-missing-test-package", cache.resolve())
            except subprocess.CalledProcessError:
                pass
            else:
                sys.exit("unexpected success for absent package")
            if saved != manifest.read_bytes():
                sys.exit("failed installation changed the published package environment")
        finally:
            # Test data includes service-account ownership from the subordinate mapping.
            subprocess.run(namespace["MAPPED"] + ["/usr/bin/rm", "-rf", "--one-file-system", "--", state],
                           check=True)
    print("OK: real offline XBPS installation, idempotent retry, ordinary user execution, and rollback.")


if __name__ == "__main__":
    main()
