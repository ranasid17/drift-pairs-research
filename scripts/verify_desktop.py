"""Check locally built desktop bundles before host testing. No extraction or Docker daemon."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import tarfile
from zipfile import ZipFile


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify_image(stream, image, arch):
    # Docker save can put the config before manifest.json. Keep only small
    # metadata members in memory, never unpack the filesystem layers.
    metadata = {}
    files = set()
    with tarfile.open(fileobj=stream, mode="r|") as archive:
        for member in archive:
            if not member.isfile():
                continue
            require(member.name not in files, "Duplicate Docker archive member")
            files.add(member.name)
            if member.size <= 256 * 1024:
                if member.name == "manifest.json" or member.name.startswith("blobs/sha256/"):
                    require(len(metadata) < 128 and member.name not in metadata, "Unexpected image metadata")
                    metadata[member.name] = archive.extractfile(member).read()
    manifest, = json.loads(metadata["manifest.json"])
    require(manifest["Layers"] and files.issuperset(manifest["Layers"]), "Missing image layer")
    require(manifest["RepoTags"] == [image], "Unexpected Docker image tag")
    raw = metadata[manifest["Config"]]
    require(manifest["Config"] == "blobs/sha256/" + hashlib.sha256(raw).hexdigest(), "Invalid image config")
    config = json.loads(raw)
    require((config["os"], config["architecture"]) == ("linux", arch), "Wrong image platform")
    require(config["config"]["User"] == "10001:10001", "Unexpected container user")


def verify_bundle(path, revision, version, arch):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    require(path.with_suffix(".zip.sha256").read_text() == f"{digest}  {path.name}\n", "Checksum mismatch")
    extension = "command" if arch == "arm64" else "bat"
    launchers = {f"{action} OpenMarketKit.{extension}" for action in ("Start", "Stop")}
    expected = launchers | {"compose.yaml", "REVISION.txt", "README.txt", "LICENSE", "drift-web.tar"}
    with ZipFile(path) as bundle:
        require(sorted(bundle.namelist()) == sorted(expected), "Unexpected desktop ZIP entries")
        require(bundle.testzip() is None, "Desktop ZIP failed CRC verification")
        require(bundle.read("REVISION.txt") == (revision + "\n").encode(), "Wrong source revision")
        for name in launchers:
            if extension == "command":
                require(bundle.getinfo(name).external_attr >> 16 & 0o100, "Launcher is not executable")
            require(b"docker compose -p drift-web -f compose.yaml" in bundle.read(name), "Wrong launcher project")
        config = json.loads(bundle.read("compose.yaml"))
        image = f"drift-web:{version}-{arch}-{revision[:12]}"
        web = config["services"]["web"]
        require(web["platform"] == "linux/" + arch and web["image"] == image, "Wrong Compose target")
        require(web["pull_policy"] == "never" and "build" not in web, "Offline image required")
        port, = web["ports"]
        require((port["host_ip"], str(port["published"]), port["target"]) ==
                ("127.0.0.1", "8765", 8765), "Wrong loopback binding")
        mount, = web["volumes"]
        require(config["volumes"] == {"downloads": {}} and
                (mount["type"], mount["source"], mount["target"]) ==
                ("volume", "downloads", "/workspace"), "Expected the project-local library")
        with bundle.open("drift-web.tar") as stream:
            verify_image(stream, image, arch)
    return {"file": path.name, "sha256": digest, "image": image}


def verify_pair(folder, version, revision):
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Use the full candidate commit")
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.]+)?", version), "Invalid version")
    return {"revision": revision, "archives": [
        verify_bundle(folder / f"OpenMarketKit-{version}-{label}.zip", revision, version, arch)
        for label, arch in (("macOS-arm64", "arm64"), ("Windows-x64", "amd64"))
    ]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("version")
    parser.add_argument("revision")
    args = parser.parse_args()
    print(json.dumps(verify_pair(args.folder, args.version, args.revision), indent=2))
