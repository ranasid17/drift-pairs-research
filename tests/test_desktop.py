import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo

from scripts.verify_desktop import verify_pair


class DesktopTests(unittest.TestCase):
    revision = "a" * 40
    version = "0.2.0-rc.1"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.make("Windows-x64", "amd64", "bat")

    def make(self, label="macOS-arm64", arch="arm64", ext="command", *,
             platform=None, address="127.0.0.1", executable=True):
        path = self.root / f"OpenMarketKit-{self.version}-{label}.zip"
        tag = f"drift-web:{self.version}-{arch}-{self.revision[:12]}"
        config = json.dumps({"architecture": platform or arch, "os": "linux",
                             "config": {"User": "10001:10001"}}).encode()
        name = "blobs/sha256/" + hashlib.sha256(config).hexdigest()
        manifest = [{"Config": name, "RepoTags": [tag], "Layers": ["layer"]}]
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for key, data in [(name, config), ("layer", b"abc"), ("manifest.json", json.dumps(manifest).encode())]:
                entry = tarfile.TarInfo(key)
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
        web = {"image": tag, "platform": "linux/" + arch, "pull_policy": "never",
               "ports": [{"host_ip": address, "published": "8765", "target": 8765}],
               "volumes": [{"type": "volume", "source": "downloads", "target": "/workspace"}]}
        with ZipFile(path, "w") as bundle:
            bundle.writestr("drift-web.tar", stream.getvalue())
            bundle.writestr("REVISION.txt", self.revision + "\n")
            bundle.writestr("compose.yaml", json.dumps({"services": {"web": web}, "volumes": {"downloads": {}}}))
            for item in ("README.txt", "LICENSE"):
                bundle.writestr(item, "example")
            for action in ("Start", "Stop"):
                info = ZipInfo(f"{action} OpenMarketKit.{ext}")
                info.external_attr = (0o755 if executable else 0o644) << 16
                bundle.writestr(info, "docker compose -p drift-web -f compose.yaml")
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        path.with_suffix(".zip.sha256").write_text(f"{checksum}  {path.name}\n")
        return path

    def test_verify_pair_and_reject_stale_evidence(self):
        path = self.make()
        self.assertEqual(len(verify_pair(self.root, self.version, self.revision)["archives"]), 2)
        with self.assertRaisesRegex(ValueError, "revision"):
            verify_pair(self.root, self.version, "b" * 40)
        path.with_suffix(".zip.sha256").write_text("stale")
        with self.assertRaisesRegex(ValueError, "Checksum"):
            verify_pair(self.root, self.version, self.revision)

    def test_reject_mispackaged_assets_even_with_matching_checksum(self):
        for change, reason in [({"address": "0.0.0.0"}, "loopback"), ({"platform": "amd64"}, "platform"),
                               ({"executable": False}, "executable")]:
            with self.subTest(change=change):
                self.make(**change)
                with self.assertRaisesRegex(ValueError, reason):
                    verify_pair(self.root, self.version, self.revision)
