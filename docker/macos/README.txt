OpenMarketKit for Mac with Apple Silicon

Install and start Docker Desktop for Apple Silicon.
https://docs.docker.com/desktop/setup/install/mac-install/

Extract the entire ZIP in Finder. Stop any existing OpenMarketKit service using port
8765. Double-click Start OpenMarketKit.command. A Terminal window shows progress.
When ready, OpenMarketKit opens in your browser at http://127.0.0.1:8765/.
If macOS blocks a launcher, verify the download source and SHA-256 checksum
before reviewing the prompt in System Settings > Privacy & Security.

Enter your Massive key in the browser. Choose a stock or options download.
Use Saved data to inspect coverage and export Parquet or an options ZIP.

Disconnect and double-click Stop OpenMarketKit.command to stop the service.
Closing the browser leaves OpenMarketKit running. Restart to browse saved downloads
without a key. Versions on the same Docker engine share drift-web_downloads.
Deleting that volume or resetting Docker Desktop can erase your downloads.
