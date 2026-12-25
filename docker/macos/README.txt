OpenMarketKit for Mac with Apple Silicon

Install and start Docker Desktop for Apple Silicon.
https://docs.docker.com/desktop/setup/install/mac-install/

Upgrading from Drift? Stop the old service first and back up the entire
drift-web_downloads volume while stopped. Test recovery on a copy before
starting this version. Both versions use the same library.

Extract the entire ZIP in Finder. Stop any existing OpenMarketKit service using port
8765. Double-click Start OpenMarketKit.command. A Terminal window shows progress.
When ready, OpenMarketKit opens in your browser at http://127.0.0.1:8765/.
If macOS blocks a launcher, verify the download source and SHA-256 checksum
before reviewing the prompt in System Settings > Privacy & Security.

Start offline with Import > Try synthetic example. Open Saved data to check
Data Health, compare versions and export a report. Keep private reports and
data files local. A replay recipe still needs the original inputs.

For optional online downloads, enter your Massive key in the browser.
Choose a stock or options download.
Use Saved data to inspect coverage and export Parquet or an options ZIP.

Disconnect and double-click Stop OpenMarketKit.command to stop the service.
Closing the browser leaves OpenMarketKit running. Restart to browse saved downloads
without a key. Versions on the same Docker engine share drift-web_downloads.
Deleting that volume or resetting Docker Desktop can erase your downloads.
