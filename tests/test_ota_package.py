import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
import ota_package as ota

class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.web, self.dist = self.root/"web", self.root/"dist"
        self.dist.mkdir()
        for name in ota.REQUIRED:
            p = self.web/name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(name.encode())
        self.bundle = self.dist/ota.ASSETS["web"]

    def tearDown(self):
        self.tmp.cleanup()

    def test_deterministic_and_corrupt(self):
        ota.build_bundle(self.web, self.bundle)
        original = self.bundle.read_bytes()
        ota.build_bundle(self.web, self.bundle)
        self.assertEqual(original, self.bundle.read_bytes())
        self.assertEqual(ota.inspect_bundle(original), ota.REQUIRED)
        for raw in (original[:-1], original+b"x", original[:-1]+bytes([original[-1]^1])):
            with self.assertRaises(ValueError):
                ota.inspect_bundle(raw)

    def test_paths_missing_and_limits(self):
        for name in ("../x", "/absolute", "a//b", "a/./b", "a\\b", "a"*61):
            self.assertFalse(ota.path_ok(name), name)
        (self.web/"index.html").unlink()
        with self.assertRaises(ValueError):
            ota.build_bundle(self.web, self.bundle)
        (self.web/"index.html").write_bytes(b"x"*(ota.MAX_FILE+1))
        with self.assertRaises(ValueError):
            ota.build_bundle(self.web, self.bundle)

    def test_signature_and_asset_integrity(self):
        ota.build_bundle(self.web, self.bundle)
        for key in ("rndis", "ncm"):
            (self.dist/ota.ASSETS[key]).write_bytes(b"\xe9test-image")
        value = ota.manifest(self.dist, "1.2.1", "a"*40, "hub-1-1")
        path = self.dist/"ota-manifest.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        priv, pub = self.root/"private.pem", self.root/"public.pem"
        subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(priv)], check=True)
        subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True)
        ota.sign(self.dist, priv)
        self.assertEqual(ota.verify(self.dist, pub), value)
        (self.dist/ota.ASSETS["rndis"]).write_bytes(b"\xe9wrong-image")
        with self.assertRaises(ValueError):
            ota.verify(self.dist, pub)
        path.write_text(json.dumps(dict(value, version="1.2.2")), encoding="utf-8")
        with self.assertRaises(subprocess.CalledProcessError):
            ota.verify(self.dist, pub)

    def test_identity(self):
        for v in ("01.2.1", "1.2", "1.2.1-rc", "-1.2.3"):
            with self.assertRaises(ValueError):
                ota.validate_identity(v, "a"*40, "hub-1-1")

if __name__ == "__main__":
    unittest.main()
