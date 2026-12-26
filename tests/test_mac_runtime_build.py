"""Platform-independent checks for the Apple Silicon probe builder."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts import build_mac_runtime as runtime


class MacRuntimeBuildTests(unittest.TestCase):
    def test_resources_track_assets_contracts_and_source_only(self):
        files = set(runtime.resources())
        for name, target in (("ui/index.html", "ui"), ("ui/workspace.css", "ui"),
                             ("src/drift_data/provider/doctor.py", "drift_data/provider"),
                             ("src/drift_data/contracts/registry.json", "drift_data/contracts")):
            self.assertIn(f"{runtime.ROOT / name}:{target}", files)
        self.assertFalse(any("/tests/" in item.split(str(runtime.ROOT))[-1] for item in files))
        self.assertFalse(any(item.endswith(".py:ui") for item in files))

    def test_mac_build_wheels_locked_and_wrong_version_rejected(self):
        lock = runtime.ROOT / "scripts/requirements-macos.lock"
        for row in lock.read_text().splitlines()[1:]:
            self.assertRegex(row, r"^[\w-]+==[\d.]+ --hash=sha256:[0-9a-f]{64}$")
        with patch.object(runtime.importlib.metadata, "version", return_value="0"):
            with self.assertRaisesRegex(ValueError, "Unexpected version"):
                runtime.inventory()

    def test_smoke_rejects_source_drift_and_isolates_the_frozen_process(self):
        with patch.object(runtime.subprocess, "check_output", side_effect=[b'{"source":"a"}', b'{"source":"b"}']) as run:
            with self.assertRaisesRegex(ValueError, "differs from source"):
                runtime.smoke("worker")
            env = run.call_args.kwargs["env"]
            self.assertEqual(set(env), {"PATH", "PYTHONTZPATH", "HOME"})
            self.assertEqual(run.call_args.kwargs["cwd"], env["HOME"])

    def test_refuses_existing_output_before_freezing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime, "inventory"), \
                patch.object(runtime.sys, "platform", "darwin"), \
                patch.object(runtime.platform, "machine", return_value="arm64"), \
                patch.object(runtime.platform, "python_version", return_value="3.15.2"), \
                patch.object(runtime.subprocess, "run") as run:
            with self.assertRaises(FileExistsError):
                runtime.build(Path(tmp))
            run.assert_not_called()
