"""Mac probe packaging checks that run without Apple developer tools."""
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch

from scripts import package_mac_probe as package


class ProbePackagingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "Test volume"
        self.root.mkdir()
        self.app = self.root / package.APP
        self.contents = self.app / "Contents"
        for folder in ("MacOS", "Resources", "Frameworks"):
            (self.contents / folder).mkdir(parents=True)
        self.worker = self.contents / "MacOS" / package.runtime.BINARY
        self.worker.write_bytes(b"probe")
        self.worker.chmod(0o755)
        self.info = self.contents / "Info.plist"
        self.info.write_bytes(plistlib.dumps(package.METADATA))

    def test_layout_checks_metadata_mode_and_architecture(self):
        with patch.object(package.subprocess, "check_output", return_value="arm64\n") as lipo:
            self.assertEqual(package.check_layout(self.app), self.worker)
            lipo.return_value = "x86_64"
            with self.assertRaisesRegex(ValueError, "Apple Silicon"):
                package.check_layout(self.app)
        self.worker.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "executable"):
            package.check_layout(self.app)
        self.info.write_bytes(plistlib.dumps(dict(package.METADATA, CFBundleExecutable="other")))
        with self.assertRaisesRegex(ValueError, "metadata"):
            package.check_layout(self.app)

    def test_does_not_publish_partial_or_replace_existing_directory(self):
        target = self.root / "Build with spaces"
        with patch.object(package, "assemble", side_effect=RuntimeError("failed")):
            with self.assertRaises(RuntimeError):
                package.package(target)
            self.assertFalse(target.exists())
            with self.assertRaises(FileExistsError):
                package.package(self.app)
            self.assertEqual(self.worker.read_bytes(), b"probe")
