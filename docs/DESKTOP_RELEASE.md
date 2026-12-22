# OpenMarketKit desktop packaging

Run `python scripts/package_desktop.py 0.2.0-rc.1 --output /tmp/omk-build` from a clean committed candidate. Check both ZIPs and their adjacent SHA-256 files inside OpenMarketKit-0.2.0-rc.1. Launcher names now use OpenMarketKit. Preserve the drift-web Compose project and archive, verify the included revision, and run the host checks below against copies. Never republish a historical tag.

## Historical Drift v0.1.0-beta.3 release roadmap

## Build both downloads (#125)

Use a checkout of the intended merged commit, Python 3.15, Docker Desktop
with Linux arm64 and amd64 build support, Docker API 1.48+ and Compose v2+.

```sh
python scripts/package_desktop.py 0.1.0-beta.3 --output /tmp/drift-release
cd /tmp/drift-release/Drift-0.1.0-beta.3
shasum -a 256 -c *.sha256
```

The builder archives committed HEAD once, excluding local edits. It writes
Drift-0.1.0-beta.3-macOS-arm64.zip and Drift-0.1.0-beta.3-Windows-x64.zip
with adjacent checksums into a fresh version folder. Both contain REVISION.txt.
Preserve the exact files through acceptance. Each package includes the Linux
web image, launchers, Compose settings, license and README. Docker Desktop
stores saved data in drift-web_downloads across upgrades on that engine.
Stop previous Drift instances before starting a candidate.

## Native acceptance (#126 and #95)

1. Record OS, CPU, Docker Desktop and Compose versions, revision and ZIP
   checksum. Test a browser download on each target host. Check the hash
   before extraction. Use Finder on Apple Silicon or Extract All on Windows
   x64, choosing a folder with spaces. Record any security prompts.
2. Start Docker Desktop with Linux containers. Double-click Start Drift.command
   on Mac or Start Drift.bat on Windows. Check that the local page opens at
   http://127.0.0.1:8765/ and that Saved data is accessible before connecting.
3. Enter a session key. Download raw and split-adjusted stock data, inspect
   coverage and export both Parquet files. Discover a dated options chain,
   preview a small selection, complete the job and export its Parquet ZIP.
4. Disconnect, double-click the corresponding Stop launcher and verify exit.
   Restart, reopen both types of saved data offline and compare repeated
   export checksums. Stop again. Record sanitized results and limitations
   in the host issue. See [Windows details](WINDOWS_DEMO.md) for WSL checks.

## Publish (#127)

After both native checks and owner approval, tag the verified commit once
as v0.1.0-beta.3. Attach the two tested ZIPs and both checksum files to one
GitHub prerelease. Include prerequisites, setup instructions and known
limitations. Download the published assets and compare their hashes with
the accepted files. Link the release in #91.
