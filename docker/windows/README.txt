OpenMarketKit for Windows x64

Install and start Docker Desktop for Windows with WSL 2 and Linux containers.
https://docs.docker.com/desktop/setup/install/windows-install/

Upgrading from Drift? Stop the old service first and back up the entire
drift-web_downloads volume while stopped. Test recovery on a copy before
starting this version. Both versions use the same library.

Extract the entire ZIP to a local folder. Double-click Start OpenMarketKit.bat.
The image loads locally and the browser opens when OpenMarketKit is ready.
If needed, browse to http://127.0.0.1:8765/ using this exact address.
Close any other OpenMarketKit service first. This bundle uses port 8765.

Start offline with Import > Try synthetic example. Open Saved data to check
Data Health, compare versions and export a report. Keep private reports and
data files local. A replay recipe still needs the original inputs.

For optional online downloads, enter your Massive key in the browser.
Choose a ticker, dates and price basis. Review the request and select
Download and save.
For options, discover a chain and preview the request before downloading.
Export Parquet or an options ZIP from Saved data. Disconnect after use.

Double-click Stop OpenMarketKit.bat when finished. Closing the tab leaves OpenMarketKit running.
Start again and open Saved data without a key. Downloads live in the Docker
volume drift-web_downloads shared by releases on the same Docker engine.
Deleting this volume or resetting Docker Desktop can erase local downloads.
