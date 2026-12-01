import contextlib
import io
from pathlib import Path
from runpy import run_path
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "overlay/usr/local/bin/ramusb-fetch"
fetch = run_path(str(SCRIPT))
transport = fetch["transport"]


class MirrorTests(unittest.TestCase):
    def test_tor_and_i2p_use_only_the_selected_local_proxy(self):
        tor = transport("tor", fetch["TOR_MIRROR"])
        self.assertEqual("socks5h://localhost/run/ramusb-tor/socks", tor[tor.index("--proxy") + 1])
        self.assertEqual("", tor[tor.index("--noproxy") + 1])
        i2p = transport("i2p", "http://mirror.i2p/void/current")
        self.assertEqual("http://127.0.0.1:4444", i2p[i2p.index("--proxy") + 1])
        self.assertEqual("", i2p[i2p.index("--noproxy") + 1])

    def test_rejects_wrong_network_and_malformed_urls_before_route_lookup(self):
        invalid = (
            ("tor", "https://example.org/current"),
            ("tor", "http://short.onion/current"),
            ("i2p", "http://mirror.i2p.example.org/current"),
            ("i2p", "file:///mirror.i2p/current"),
            ("i2p", "http://user:pass@mirror.i2p/current"),
            ("i2p", "http://mirror.i2p:65536/current"),
            ("i2p", "http://mirror.i2p/current/../other"),
            ("i2p", "http://mirror.i2p/current/%2e%2e/other"),
            ("i2p", "http://mirror.i2p/current?repo=other"),
            ("i2p", "http://mirror.i2p/current#section"),
            ("i2p", "http://mirror.i2p/current\n"),
            ("ygg", "http://mirror.example.org/current"),
            ("ygg", "http://[2001:db8::1]/current"),
            ("ygg", "http://[200::1%25eth0]/current"),
            ("ygg", "http://[200::1]extra/current"),
        )
        with patch("subprocess.check_output") as lookup:
            for network, url in invalid:
                with self.subTest(network=network, url=url), self.assertRaises(ValueError):
                    transport(network, url)
            lookup.assert_not_called()

    def test_ygg_requires_matching_route_and_binds_interface(self):
        mirror = "http://[300::42]:8080/current"
        with patch("subprocess.check_output", return_value=b'[{"dev":"ygg0"}]') as lookup:
            options = transport("ygg", mirror)
            self.assertIn("300::42", lookup.call_args.args[0])
            self.assertEqual("if!ygg0", options[options.index("--interface") + 1])
            self.assertEqual("*", options[options.index("--noproxy") + 1])
        for result in (b"[]", b'[{"dev":"eth0"}]'):
            with self.subTest(route=result), patch("subprocess.check_output", return_value=result):
                with self.assertRaises(ValueError):
                    transport("ygg", mirror)

    def test_cli_requires_explicit_i2p_and_ygg_mirrors(self):
        for network in ("i2p", "ygg"):
            with self.subTest(network=network), patch("sys.argv", [str(SCRIPT), network, "wtype"]):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                    fetch["main"]()
                self.assertEqual(2, error.exception.code)
