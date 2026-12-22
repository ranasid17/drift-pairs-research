OpenMarketKit for Windows x64

Install and start Docker Desktop for Windows with WSL 2 and Linux containers.
https://docs.docker.com/desktop/setup/install/windows-install/

Extract the entire ZIP to a local folder. Double-click Start OpenMarketKit.bat.
The image loads locally and the browser opens when OpenMarketKit is ready.
If needed, browse to http://127.0.0.1:8765/ using this exact address.
Close any other OpenMarketKit service first. This bundle uses port 8765.

Enter your Massive key in the browser to download daily bars. Choose a ticker,
dates and price basis. Review the request and select Download and save.
For options, discover a chain and preview the request before downloading.
Export Parquet or an options ZIP from Saved data. Disconnect after use.

Double-click Stop OpenMarketKit.bat when finished. Closing the tab leaves OpenMarketKit running.
Start again and open Saved data without a key. Downloads live in the Docker
volume drift-web_downloads shared by releases on the same Docker engine.
Deleting this volume or resetting Docker Desktop can erase local downloads.
