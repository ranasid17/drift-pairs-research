"""Build an internal .app and disk image for packaging checks only."""
import argparse
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import tempfile

if __package__:
    from . import build_mac_runtime as runtime
else:
    import build_mac_runtime as runtime

NAME = "OpenMarketKit Internal Probe"
APP = NAME + ".app"
IMAGE = "OpenMarketKit-Internal-Probe-arm64.dmg"
BUNDLE_ID = "org.openmarketkit.internal.probe"
METADATA = {
    "CFBundleDisplayName": NAME,
    "CFBundleName": NAME,
    "CFBundleIdentifier": BUNDLE_ID,
    "CFBundleExecutable": runtime.BINARY,
    "CFBundlePackageType": "APPL",
    "CFBundleShortVersionString": "0.0.1",
    "CFBundleVersion": "1",
}
NOTICE = """OpenMarketKit · internal packaging probe

For local development only. This build checks the Mac runtime and exits.
It has no launcher, workspace, installer or provider access.
See docs/MAC_PACKAGING.md in the matching checkout for verification.
"""


def check_layout(app):
    if app.name != APP or app.is_symlink():
        raise ValueError("Unexpected probe bundle")
    contents = app / "Contents"
    info = plistlib.loads((contents / "Info.plist").read_bytes())
    if any(info.get(key) != value for key, value in METADATA.items()):
        raise ValueError("Unexpected probe metadata")
    for folder in ("MacOS", "Resources", "Frameworks"):
        if not (contents / folder).is_dir() or (contents / folder).is_symlink():
            raise ValueError(f"Missing bundle directory {folder}")
    worker = contents / "MacOS" / runtime.BINARY
    if worker.is_symlink() or not worker.is_file() or not os.access(worker, os.X_OK):
        raise ValueError("Missing probe executable")
    if subprocess.check_output(["/usr/bin/lipo", "-archs", worker], text=True).strip() != "arm64":
        raise ValueError("Expected an Apple Silicon probe")
    return worker


def assemble(output):
    # Keep only the app, license and readme in the image, never build folders.
    volume = output / "volume"
    volume.mkdir()
    app = volume / APP
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        frozen = Path(tmp) / "dist"
        runtime.freeze(frozen, bundle_id=BUNDLE_ID)
        (frozen / f"{runtime.BINARY}.app").rename(app)
    plist = app / "Contents/Info.plist"
    info = plistlib.loads(plist.read_bytes())
    info.update(METADATA)
    plist.write_bytes(plistlib.dumps(info))
    # Refresh the ad-hoc bundle seal after changing the plist.
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", app], check=True)
    runtime.smoke(check_layout(app))
    shutil.copyfile(runtime.ROOT / "LICENSE", volume / "LICENSE")
    (volume / "README.txt").write_text(NOTICE)
    image = output / IMAGE
    subprocess.run(["/usr/bin/hdiutil", "create", "-srcfolder", volume, "-volname", NAME,
                    "-fs", "HFS+", "-format", "UDZO", image], check=True)
    subprocess.run(["/usr/bin/hdiutil", "verify", image], check=True)


def package(destination):
    destination = destination.absolute()
    if os.path.lexists(destination):
        raise FileExistsError("Choose a new output directory")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "probe"
        staged.mkdir(mode=0o700)
        assemble(staged)
        staged.rename(destination)
    return destination / IMAGE


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    print(package(parser.parse_args().destination))
