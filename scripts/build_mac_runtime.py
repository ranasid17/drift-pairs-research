"""Freeze and compare the internal Apple Silicon runtime probe to its source."""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "scripts/mac_probe.py"
LOCKS = ("requirements.lock", "ui/requirements-ui.lock", "scripts/requirements-macos.lock")
BINARY = "omk-worker"


def inventory():
    pins = {}
    for lock in LOCKS:
        for name, pin in re.findall(r"^([\w.-]+)==([^\s\\]+)", (ROOT / lock).read_text(), re.M):
            if importlib.metadata.version(name) != pin:
                raise ValueError(f"Unexpected version of {name} in build environment")
            pins[name] = pin
    return pins


def resources():
    # Fingerprints read the original files. Never glob untracked local data into the bundle.
    names = subprocess.check_output(["git", "ls-files", "-z", "src/drift_data", "ui"], cwd=ROOT)
    for name in names.decode().split("\0"):
        path = Path(name)
        if name.startswith("src/drift_data/") and path.suffix in (".py", ".json"):
            target = path.relative_to("src").parent
        elif path.parent == Path("ui") and path.suffix in (".html", ".css", ".js"):
            target = path.parent
        else:
            continue
        if (ROOT / path).resolve() != ROOT / path:
            raise ValueError(f"Unexpected link in package inputs: {path}")
        yield f"{ROOT / path}:{target}"


def smoke(executable):
    with tempfile.TemporaryDirectory() as home:
        env = {"HOME": home, "PATH": "/usr/bin:/bin", "PYTHONTZPATH": ""}
        source = subprocess.check_output(
            [sys.executable, str(PROBE)], cwd=home, timeout=90,
            env={**env, "PYTHONPATH": os.pathsep.join(map(str, (ROOT, ROOT / "src")))})
        frozen = subprocess.check_output([executable], cwd=home, timeout=90, env=env)
        if json.loads(source) != json.loads(frozen):
            raise ValueError("Bundled runtime differs from source")
        return json.loads(frozen)


def freeze(destination, *, bundle_id=None):
    if (sys.platform, platform.machine(), platform.python_version()) != ("darwin", "arm64", "3.15.2"):
        raise ValueError("Build with native shared-library CPython 3.15.2 on Apple Silicon")
    pins = inventory()
    destination = destination.absolute()
    destination.mkdir(mode=0o700)
    with tempfile.TemporaryDirectory() as tmp:
        args = [sys.executable, "-I", "-m", "PyInstaller", "--onedir", "--collect-all", "tzdata", "--target-arch", "arm64",
                "--distpath", destination, "--specpath", tmp, "--workpath", tmp,
                "--paths", ROOT, "--paths", ROOT / "src", "--name", BINARY]
        if bundle_id:
            args += ["--windowed", "--osx-bundle-identifier", bundle_id]
        for name in sorted(set(pins) - {"setuptools", "wheel", "altgraph", "macholib", "pyinstaller", "pyinstaller-hooks-contrib"}):
            args += ["--copy-metadata", name]
        for resource in resources():
            args += ["--add-data", resource]
        subprocess.run([*args, PROBE], check=True, cwd=tmp,
                       env={**os.environ, "PYINSTALLER_CONFIG_DIR": tmp})


def build(destination):
    freeze(destination)
    return smoke(destination.absolute() / BINARY / BINARY)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    print(json.dumps(build(parser.parse_args().destination), sort_keys=True))
