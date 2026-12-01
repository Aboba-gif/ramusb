import base64
import importlib.machinery
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "overlay/usr/local/sbin/ramusb-bridges"
loader = importlib.machinery.SourceFileLoader("ramusb_bridges", str(SCRIPT))
bridges = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(bridges)
CERT = base64.b64encode(bytes(range(52))).decode().rstrip("=")
FP = "d012345678" * 4


class BridgeParserTests(unittest.TestCase):
    def test_mixed_windows_batch_and_duplicates(self):
        mixed = [
            "# example only",
            f"Bridge obfs4 192.0.2.1:443 {FP} cert={CERT} iat-mode=1",
            f"obfs4 192.0.2.1:443 {FP.upper()} iat-mode=1 cert={CERT}",
            f"webtunnel [2001:db8::1]:443 {FP} url=https://example.invalid/t ver=0.0.1",
            f"meek_lite 192.0.2.2:443 {FP} url=https://example.invalid/ front=example.org",
            f"snowflake 192.0.2.3:80 {FP} fingerprint={FP} ice=stun:example.invalid:3478",
        ] + [f"192.0.2.{num}:9001 {FP}" for num in range(2, 18)]
        result = bridges.parse_batch(("\r\n".join(mixed) + "\r\n").encode("utf-8-sig"))
        self.assertEqual(20, len(result))
        self.assertEqual(f"Bridge obfs4 192.0.2.1:443 {FP.upper()} cert={CERT} iat-mode=1", result[0])
        self.assertTrue(all(line.startswith("Bridge ") for line in result))

    def test_rejects_directives_and_bad_lines_without_echoing_private_tokens(self):
        invalid_lines = [
            "SocksPort 0", "%include /private/secret", "newtransport 192.0.2.1:443",
            "192.0.2.1:0", "192.0.2.1:65536", "not.example:443", "192.0.2.1:443 bad",
            f"Bridge obfs4 192.0.2.1:443 {FP} cert=SECRET iat-mode=1",
            f"Bridge obfs4 192.0.2.1:443 {FP} cert={CERT} iat-mode=77",
            "webtunnel 192.0.2.1:443 url=file:///etc/passwd",
            "webtunnel 192.0.2.1:443 url=https://[SECRET",
            "webtunnel 192.0.2.1:443 url=https://secret.invalid\\",
            "webtunnel 192.0.2.1:443 url=https://example.invalid url=http://example.invalid",
            "192.0.2.1:8443\rSocksPort 0", "192.0.2.1:8443\x00",
        ]
        for line in invalid_lines:
            with self.subTest(line=line):
                with self.assertRaises(bridges.BridgeError) as caught:
                    bridges.parse_batch(("192.0.2.1:443\n" + line).encode())
                self.assertIn("line 2", str(caught.exception))
                self.assertNotIn("SECRET", str(caught.exception))
                self.assertNotIn(line, str(caught.exception))

    def test_rejects_empty_and_oversized_files(self):
        for data in (b"", b"# only a comment\n", b"\xff", b"x" * (bridges.LIMIT + 1)):
            with self.assertRaises(bridges.BridgeError):
                bridges.parse_batch(data)

    def test_candidate_contains_required_policy_and_all_bridges(self):
        policy = SCRIPT.parents[3] / "etc/ramusb/torrc.base"
        lines = bridges.parse_batch(b"192.0.2.1:443\n192.0.2.3:8443")
        with patch.object(bridges, "DEFAULTS", policy):
            config = bridges.render_config(lines).splitlines()
        self.assertIn("UseBridges 1", config)
        self.assertEqual(["SocksPort unix:/run/ramusb-tor/socks WorldWritable RelaxDirModeCheck IsolateSOCKSAuth"],
                         [entry for entry in config if entry.startswith("SocksPort")])
        self.assertEqual(lines, config[-2:])
        with patch.object(bridges, "command") as command:
            bridges.validate_config("/candidate")
        self.assertEqual(["/usr/bin/chpst", "-u", "tor:tor", "/usr/bin/tor", "--verify-config", "-f", "/candidate"],
                         command.call_args.args[0])


class BridgeActivationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.current = Path(self.temp.name, "current")
        self.candidate = self.current.with_name("candidate")
        self.candidate.write_text("new")

    def test_preflight_failure_leaves_running_configuration_alone(self):
        self.current.write_text("old")
        with patch.object(bridges, "validate_config", side_effect=bridges.BridgeError("invalid")), \
                patch.object(bridges, "restart_service") as restart, self.assertRaises(bridges.BridgeError):
            bridges.activate(self.candidate, self.current)
        restart.assert_not_called()
        self.assertEqual("old", self.current.read_text())

    def test_replaces_and_starts_preflighted_configuration(self):
        self.current.write_text("old")
        with patch.object(bridges, "validate_config") as verify, patch.object(bridges, "restart_service") as restart:
            bridges.activate(self.candidate, self.current)
        verify.assert_called_once_with(self.candidate)
        restart.assert_called_once_with(True)
        self.assertEqual("new", self.current.read_text())
        self.assertFalse(self.current.with_name("previous").exists())

    def test_start_failure_restores_previous_batch_or_offline_state(self):
        for old in (None, "old"):
            with self.subTest(old=old):
                if old:
                    self.current.write_text(old)
                self.candidate.write_text("new")
                observed = []

                def restart(active):
                    observed.append((active, self.current.read_text() if self.current.exists() else None))
                    if len(observed) == 1:
                        raise bridges.BridgeError("service did not start")

                with patch.object(bridges, "validate_config"), patch.object(bridges, "restart_service", restart), \
                        self.assertRaises(bridges.BridgeError):
                    bridges.activate(self.candidate, self.current)
                self.assertEqual([(True, "new"), (old is not None, old)], observed)


if __name__ == "__main__":
    unittest.main()
