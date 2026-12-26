# OpenMarketKit desktop acceptance

## Build and identify the candidate

Use a clean committed checkout, Python 3.15, Docker Desktop with Linux
arm64 and amd64 build support, Docker API 1.48+ and Compose v2+.
Keep the release folder outside the checkout. From the repository root run

```sh
version=0.2.0-rc.1
out=$(mktemp -d)
python scripts/package_desktop.py "$version" --output "$out"
python scripts/verify_desktop.py "$out/OpenMarketKit-$version" "$version" "$(git rev-parse HEAD)"
```

The paired builder checks both ZIPs before moving them into place. The
verifier checks the revision, sidecars, expected files, executable Mac
launchers, loopback port, library mount and Docker metadata without
starting either image. Run it on trusted builds only. A matching sidecar
detects copying errors. Obtain the expected hashes independently from
the maintainer before running a download. Retain the actual archives.
A rebuild of the same commit can produce different bytes.

## Host checks for #167

Use separate clean test machines or dedicated Docker engines with synthetic
data only. Never run these launchers on an engine holding a personal library.
The default Compose project is `drift-web` and its library is
`drift-web_downloads`. Stop previous services before switching builds.
Preserve an untouched stopped backup for each upgrade and rollback.

1. Record the candidate revision and both SHA-256 values. Check the
   downloaded ZIP with `shasum -a 256` on Mac or `Get-FileHash -Algorithm SHA256`
   on Windows. Extract into a path with spaces using Finder or Extract All.
   Check REVISION.txt. Record security prompts and any manual steps.
2. Start Docker Desktop in Linux mode. Double-click Start OpenMarketKit
   (.command on Mac, .bat on Windows). Verify the page opens on 127.0.0.1
   port 8765 and a clean Saved data view is empty. Without connecting,
   choose **Import → Try synthetic example** in the running desktop app.
   In **Saved data**, check Health for synthetic A. Expect five prices from
   eight selected contract-days. In **Compare daily options**, select A as
   baseline and B as candidate. Check overlap and inspect differences.
   Confirm one addition and one revised close ($6.10 to $6.15). Export
   HTML, JSON and the recipe. Keep the packaged service running for this
   test and skip the separate source fixture walkthrough.
3. Stop via the matching launcher. Restart disconnected. Check saved IDs,
   replay the recipe, and compare export hashes across restarts. Check
   a prices-only CSV reports unknown coverage. Verify old stock Parquet
   and options ZIP exports on a restored library.
4. On another isolated engine populate a beta.4 library with synthetic
   records and an interrupted job. Stop it. Use Docker Desktop volume
   export to back up the entire volume including journals. Restore into
   a fresh test engine under the same volume name. Preserve the container
   owner (UID and GID 10001), file permissions and private directory modes
   (0700). Restoring group-readable folders can prevent startup. If this
   happens, redo the restore on an empty copy with private permissions.
   Start the candidate and check IDs, counts and checkpoint state. Test cancellation,
   disconnect and explicit resume using a fixture service on a separate copy.
   Record which actions ran against the production image and which used
   fixtures. Never enter a real key for an offline test.
5. Stop the candidate. Restore the original backup into another empty
   test engine and recheck the same IDs and hashes using the matching
   beta.4 image. Preserve discrepancies and block release on data loss,
   private data exposure or silent comparison errors.

Run the installed offline and UI suites and dependency inventory as in
[offline CI](../.github/workflows/offline.yml). Run `python scripts/rehearse_upgrade.py`
with both beta tags available. Run the [browser checks](UI_LIMITATIONS.md)
and `python scripts/docker_verify.py --architecture arm64` on native
Apple Silicon. Record the native Linux CI results separately. An amd64
container on a Mac cannot establish Windows launcher or WSL behavior.

### Host receipt

Post one sanitized record per platform on [#167](https://github.com/ranasid17/openmarketkit/issues/167).
Mark each step passed, failed or untested. Include no paths, keys, files or personal data.

| Field | Record |
|---|---|
| Candidate | Revision, version, ZIP name, expected and observed SHA-256 |
| Environment | OS and build, CPU, native or emulated, Docker and Compose, browser |
| Clean install | Extraction, prompts, launcher, loopback, keyless example, stop |
| Recovery | Beta source, stopped backup, upgrade, cancel, disconnect, resume, rollback |
| Persistence | IDs and counts agree, exports match, offline replay |
| Remaining work | Failures, manual steps, fixes, retest revision and limitations |

Keep #167 open until both native receipts and release-commit checks pass.
Only then start the five voluntary sessions in #168. Recheck any changed
candidate before release. Publication and tagging require owner approval.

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
