# Windows demo delivery

The combined P0 change retires the pilot viewer and its API (#93), packages the
production web service for Intel Windows laptops (#94), then checks the extracted
bundle on Windows (#95). Keep #95 open until a Windows tester records the results.

## Build and distribute

For the two-platform release follow the [desktop roadmap](DESKTOP_RELEASE.md).
The command below builds a standalone Windows test package.

From a clean checkout of the intended revision with Python 3.15, Docker Desktop
and Compose v2 or later, run the following. The engine needs Linux amd64 build
support and Docker API 1.48 or later for platform-specific image export.

```sh
python scripts/package_windows.py 0.1.0-beta.3 --output /tmp/drift-release
```

Record the Git revision, image ID and ZIP checksum together. Share the ZIP and
its .sha256 file through a restricted download link or a GitHub prerelease
accessible to the tester. Only the builder needs source access. The ZIP includes
the web image, Compose settings, license, instructions and two batch launchers.
The image contains application code. User workspaces and keys stay outside it.

## Acceptance on a Windows Intel laptop

1. Record Windows build, processor, Docker Desktop version, WSL version and
   Docker Compose version. Start Docker Desktop with Linux containers. In
   PowerShell, check that the engine reports linux/amd64 and compare the hash
   against the supplied checksum before extracting the ZIP.

   ```powershell
   docker version --format '{{.Server.Os}}/{{.Server.Arch}}'
   docker compose version
   wsl --version
   Get-FileHash .\Drift-0.1.0-beta.3-Windows-x64.zip -Algorithm SHA256
   ```

2. Extract all files into a folder with spaces. Double-click **Start Drift.bat**.
   Check for a healthy service at http://127.0.0.1:8765/ and the two tabs
   **New download** and **Saved data**. Confirm the service starts without a
   source checkout or a registry login.
3. Enter a personal Massive key in the browser. Download an entitled date range
   for one stock in raw and split-adjusted form. Record ticker, dates, coverage
   and rows. Check each basis label and export each file. Compare the SHA256
   from Get-FileHash with the displayed Parquet checksum.
4. Disconnect, run **Stop Drift.bat**, and confirm the page stops responding.
   Start again and reopen both datasets without a key. Verify row counts,
   chart, basis and export checksums. Stop Drift again.
5. Record pass or failure for each step in #95 with the revision and ZIP hash.
   Omit credentials and private data. Report any startup errors and the last
   successful step. A Mac running the amd64 image covers only the container
   portion of this check.
