import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "overlay/usr/local/sbin/ramusb-ygg-peer"
loader = importlib.machinery.SourceFileLoader("ramusb_ygg_peer", str(SCRIPT))
ygg = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(ygg)


class PeerTests(unittest.TestCase):
    def test_network_peer_uri(self):
        for uri in ("tls://peer.example:543", "quic://[2001:db8::1]:6443",
                    "wss://peer.example/ygg", "tcp://192.0.2.1:123?key=" + "a" * 64):
            self.assertEqual(uri, ygg.peer_uri(uri))

    def test_rejects_other_schemes_bad_ports_and_multiline_input(self):
        for uri in ("unix:///root/socket", "file:///etc/passwd", "tls://x:0", "tls://x",
                    "tls://x:70000", "tls://x:443\ntls://y:333", "tls://x:443/path",
                    "tls://user@x:443", "tls://x:123#x", "tls://bad host:443"):
            with self.subTest(uri=uri), self.assertRaises(ValueError):
                ygg.peer_uri(uri)

    @unittest.skipUnless(os.name == "posix", "live service locking uses Linux flock")
    def test_offline_defaults_incremental_retry_and_rollback(self):
        with tempfile.TemporaryDirectory() as t:
            state = Path(t) / "state"
            config = state / "config.json"
            with patch.object(ygg, "STATE", state), patch.object(ygg, "CONFIG", config), \
                    patch.object(ygg, "SEED", Path(t) / "no-seed"), \
                    patch.object(ygg.subprocess, "check_output", return_value=b'{"PrivateKey":"fixture"}') as gen:
                ygg.initialize()
                initial = json.loads(config.read_text())
                self.assertEqual([], initial["Peers"])
                self.assertEqual([], initial["Listen"])
                self.assertEqual([], initial["MulticastInterfaces"])
                self.assertEqual("ygg0", initial["IfName"])
                self.assertEqual("unix:///run/ramusb-ygg/admin.sock", initial["AdminListen"])
                peer = "tls://example.invalid:443"
                with patch.object(ygg, "restart") as restart:
                    self.assertTrue(ygg.add(peer))
                    self.assertFalse(ygg.add(peer))
                    restart.assert_called_once()
                after_add = config.read_bytes()
                with patch.object(ygg, "restart", side_effect=[RuntimeError("offline"), None]), \
                        self.assertRaises(RuntimeError):
                    ygg.add("tls://second.invalid:443")
                self.assertEqual(after_add, config.read_bytes())
                self.assertEqual("fixture", json.loads(after_add)["PrivateKey"])
                self.assertEqual(1, gen.call_count)
