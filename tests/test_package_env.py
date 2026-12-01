from pathlib import Path
import runpy
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "overlay/usr/local/bin/ramusb-pkg"
pkg = runpy.run_path(str(SCRIPT))


class TransactionTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.state = Path(self.scratch.name)
        self.update_db(self.state / "base", b"original")

    @staticmethod
    def update_db(layer, contents):
        db = layer / "var/db/xbps"
        db.mkdir(parents=True)
        (db / "pkgdb-0.38.plist").write_bytes(contents)

    def test_success_publishes_once_and_repeat_preserves_the_current_layer(self):
        with pkg["transaction"](self.state, []) as layer:
            self.update_db(layer, b"new database")
        layers = (self.state / "layers").read_text().splitlines()
        self.assertEqual([layer.name], layers)
        self.assertEqual(layer / "var/db/xbps", pkg["package_db"](self.state, layers))
        with pkg["transaction"](self.state, layers) as repeated:
            self.update_db(repeated, b"new database")
        self.assertEqual(layers, (self.state / "layers").read_text().splitlines())
        self.assertFalse(repeated.exists())

    def test_installer_failure_does_not_publish_partial_files(self):
        with self.assertRaises(subprocess.CalledProcessError):
            with pkg["transaction"](self.state, []) as layer:
                self.update_db(layer, b"partly written")
                raise subprocess.CalledProcessError(1, ["xbps-install"])
        self.assertFalse((self.state / "layers").exists())
        self.assertFalse(layer.exists())
        self.assertEqual(self.state / "base/var/db/xbps", pkg["package_db"](self.state, []))
