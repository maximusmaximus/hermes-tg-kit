"""Zero-network unit tests for scripts/sync_vendor.py (pin & SHA-256 vendored lock modes)."""

from __future__ import annotations

import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import sync_vendor


def _make_fake_release_tarball(version_text: str = "0.2.0") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        files = {
            f"hermes-tg-kit-v{version_text}/hermes_tg_kit/__init__.py": f'__version__ = "{version_text}"\n'.encode("utf-8"),
            f"hermes-tg-kit-v{version_text}/hermes_tg_kit/hello.py": b"VALUE = 1\n",
            f"hermes-tg-kit-v{version_text}/hermes_tg_kit/ignored.txt": b"skip me\n",
        }
        for name, content in files.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
    return buf.getvalue()


class TestSyncVendor(unittest.TestCase):
    def test_update_pin_requirements_and_pyproject(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            req = Path(td) / "requirements.txt"
            req.write_text("requests>=2.31\n", encoding="utf-8")
            changed, _ = sync_vendor.update_pin_file(req, repo="maximusmaximus/hermes-tg-kit", tag="v0.2.0")
            self.assertTrue(changed)
            self.assertIn("@v0.2.0", req.read_text(encoding="utf-8"))

            changed2, _ = sync_vendor.update_pin_file(req, repo="maximusmaximus/hermes-tg-kit", tag="v0.2.1")
            self.assertTrue(changed2)
            txt = req.read_text(encoding="utf-8")
            self.assertIn("@v0.2.1", txt)
            self.assertNotIn("@v0.2.0", txt)

            pyp = Path(td) / "pyproject.toml"
            pyp.write_text('[project]\nname = "demo"\ndependencies = ["httpx>=0.27"]\n', encoding="utf-8")
            changed3, _ = sync_vendor.update_pin_file(pyp, repo="maximusmaximus/hermes-tg-kit", tag="v0.2.1")
            self.assertTrue(changed3)
            self.assertIn("hermes-tg-kit @ git+https://github.com/maximusmaximus/hermes-tg-kit.git@v0.2.1", pyp.read_text(encoding="utf-8"))

    def test_vendor_extract_verify_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tb = _make_fake_release_tarball("0.2.0")
            lock = sync_vendor.install_vendor_from_tarball(tb, root=root, repo="maximusmaximus/hermes-tg-kit", tag="v0.2.0")
            self.assertEqual(lock["tag"], "v0.2.0")
            self.assertIn("__init__.py", lock["files"])
            self.assertNotIn("ignored.txt", lock["files"])

            ok, errs = sync_vendor.verify_vendor_lock(root)
            self.assertTrue(ok)
            self.assertEqual(errs, [])

            # Tamper check fails closed
            (root / "vendor" / "hermes_tg_kit" / "hello.py").write_text("VALUE = 999\n", encoding="utf-8")
            ok2, errs2 = sync_vendor.verify_vendor_lock(root)
            self.assertFalse(ok2)
            self.assertEqual(errs2, ["mismatch: hello.py"])


if __name__ == "__main__":
    unittest.main()
