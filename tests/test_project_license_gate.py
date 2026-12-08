import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from release_check import license_failure


class ProjectLicenseGateTests(unittest.TestCase):
    def test_requires_exact_root_file_not_third_party_notice(self):
        raw = b"Synthetic license test text, not a license grant.\n"
        reviewed = {"status": "approved", "spdx": "MIT", "sha256": hashlib.sha256(raw).hexdigest()}
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "third_party").mkdir()
            (root / "third_party" / "TEST.txt").write_bytes(raw)
            self.assertIn("top-level LICENSE", license_failure(reviewed, root))
            (root / "LICENSE").write_bytes(raw)
            self.assertIsNone(license_failure(reviewed, root))
            (root / "LICENSE").write_bytes(raw + b"change")
            self.assertIn("does not match", license_failure(reviewed, root))

    def test_unknown_or_incomplete_approval_never_passes(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIn("pending", license_failure({"status": "pending"}, root))
            self.assertIn("SPDX", license_failure({"status": "approved", "spdx": "MIT"}, root))
