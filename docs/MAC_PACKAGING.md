# Apple Silicon packaging experiment

Internal test only. This executable exercises the dependencies of OpenMarketKit.
It exits after printing a JSON report. It does not start the service, read a
personal library, contact Massive or install an application.

## Build the runtime

Use a trusted clean Git checkout on an Apple Silicon Mac with Command Line Tools,
Git and a shared-library CPython 3.15.2. The static Conda build lacks the
`libpython3.15.dylib` needed by PyInstaller. One tested alternative is a managed
CPython from uv 0.14.0. From the repository root, in a shell with uv available:

```sh
work=$(mktemp -d)
uv python install 3.15.2 --install-dir "$work/python" --no-bin
"$work/python/cpython-3.15.2-macos-aarch64-none/bin/python3.15" -m venv "$work/build"
py="$work/build/bin/python"
"$py" -m pip install --only-binary=:all: --require-hashes -r requirements.lock -r ui/requirements-ui.lock -r scripts/requirements-macos.lock
"$py" -m pip check
"$py" scripts/build_mac_runtime.py "$work/runtime"
(cd "$work" && env -i HOME="$work" PATH=/usr/bin:/bin PYTHONTZPATH='' ./runtime/omk-worker/omk-worker)
```

Only provisioning requires network access. Use a new output directory for each
build. Keep the entire `omk-worker` directory together. Its executable needs the
adjacent private runtime. The builder checks installed versions, freezes the
dependency graph and compares the source and frozen JSON reports in a temporary
home. It clears Python search paths for the executable and disables system time
zone lookup. The probe checks New York trading hours, schema loading, a CSV to
Parquet round trip, bundled certificate roots, seven workspace assets, source
fingerprints and dependency identities. CA loading alone does not verify a live
HTTPS request.

During integration keep `omk-worker` under `Contents/MacOS`. Retain the exact
`-m drift_data.option_import` child dispatch for ZIP import isolation and the
bundled CA path when replacing the no-argument probe with the native service.
Check against a valid synthetic ZIP and a corrupt one. Do not publish this
probe or use it as clean-machine evidence.

A build on macOS 15.7.3 arm64 produced a 186 MiB runtime with matching reports
outside the checkout. A separate synthetic options ZIP test exercised the
frozen decoder and verified that a corrupt archive fails. System time zones
initially masked missing data, so the build explicitly collects tzdata.
These are development-host observations only. Repeat on the integrated app.

## Package the internal app

Continue with the same build environment on a Mac that permits disk image
creation. The destination must not exist. The app and volume names deliberately
say **Internal Probe**. The probe version 0.0.1 and default packaging icon are
placeholders. Integration will supply the actual launcher, version and artwork.

```sh
"$py" scripts/package_mac_probe.py "$work/Mac packaging test"
app="$work/Mac packaging test/volume/OpenMarketKit Internal Probe.app"
(cd "$work" && env -i PATH=/usr/bin:/bin HOME="$work" PYTHONTZPATH='' "$app/Contents/MacOS/omk-worker")
```

This command runs the app executable directly so its JSON output is visible.
A Finder launch would simply run the checks and exit. The builder validates the
plist, directories, executable mode and arm64 architecture before running the
probe. It stages only the app, license and explanatory text in the disk image,
then runs `hdiutil verify` before moving the completed folder into place.
Do not use partial output from a failed build. Rebuild in a fresh directory.
