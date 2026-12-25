# Five-minute Drift demo

Before the meeting, start Docker Desktop, open Drift and save a short stock sample. Keep that result available in **Saved data** for an offline walkthrough if live access is slow. Connect before screen sharing. Allow extra time for initial installation and provider rate limits.

[Beta.3 download page and checksums](https://github.com/ranasid17/openmarketkit/releases/tag/v0.1.0-beta.3)

## Install Drift

| Computer | Install Docker Desktop once | Download Drift | Start / stop |
| --- | --- | --- | --- |
| Windows x64 (Intel or AMD) | [Windows setup](https://docs.docker.com/desktop/setup/install/windows-install/) | [Windows ZIP](https://github.com/ranasid17/openmarketkit/releases/download/v0.1.0-beta.3/Drift-0.1.0-beta.3-Windows-x64.zip) | `Start Drift.bat` / `Stop Drift.bat` |
| Mac with Apple Silicon | [Mac setup](https://docs.docker.com/desktop/setup/install/mac-install/) | [Mac ZIP](https://github.com/ranasid17/openmarketkit/releases/download/v0.1.0-beta.3/Drift-0.1.0-beta.3-macOS-arm64.zip) | `Start Drift.command` / `Stop Drift.command` |

1. Open Docker Desktop and wait for the engine to start. On Windows, use Linux containers and follow any WSL 2 setup prompts.
2. Stop any earlier copy of Drift. On Windows, right-click the ZIP and choose **Extract All**. On Mac, double-click the ZIP in Finder. Keep the extracted files together.
3. Open the extracted folder and double-click the Start file above. The first launch loads the bundled app. When ready, Drift opens in your browser. If needed, open [Drift on this computer](http://127.0.0.1:8765/) in the same browser.

## Try a first download

1. In **New download**, enter your own [Massive API key](https://massive.com/dashboard) and select **Connect**. Keep the key private when sharing your screen.
2. Choose **Stocks & ETFs**, enter **AAPL**, and pick the last full trading week within your plan. Choose **Raw (unadjusted)**, then **Review request** and **Download and save**.
3. Open **Saved data**, check the dates and coverage, and switch from **Close line** to **Candlesticks**. Choose **Export CSV** for a spreadsheet or **Export Parquet** for analysis.
4. To try **Options**, start with one completed session, choose **Find listings** on the development build (beta.3 uses manual entry), then select a listed expiration, **Calls**, and the same listed strike in both strike fields. Choose **Review options**. Check the request count before selecting **Download and save options**. Open the saved result to **Export Parquet ZIP**.

## Stop and reopen

Select **Disconnect** and double-click the Stop file. Closing the tab leaves Drift running. Start Drift again to browse saved results without a key. Downloads live in a Docker volume on this computer. Export a copy before resetting Docker Desktop.

If startup stalls, check that Docker Desktop is running, the ZIP is fully extracted and the previous Drift instance is stopped. If another browser holds the session, return to the browser Drift opened. If a security prompt blocks launch, record its wording for troubleshooting.

## Suggested walkthrough

| Time | Show |
| --- | --- |
| First minute | Start in Saved data and open a recent stock download. Compare requested dates with actual coverage. |
| Minutes 2–3 | Switch to candles. Blue outlines mean the close was at or above the open. Filled red bodies mean the close was lower. The wick shows the high and low. Inspect one session and export CSV. |
| Minute 4 | Show a one-session options preview. Explain how strikes, expirations and sessions affect the request count. Use a previously saved chain if the provider is slow. |
| Minute 5 | Disconnect and reopen the saved data. Ask which part of choosing, checking or exporting the data felt unclear. |

## Original U12 developer checks

The following source-based checks accompany the [original acceptance receipt](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/U12_RECEIPT.md). Use separate workspaces for these tests.

## Live download · about three minutes

1. Start a fresh project with the command below. Wait for **Healthy** and
   open http://127.0.0.1:8765. Confirm there is no **Offline fixture**
   banner. Leave the simulated workflow collapsed.
2. Read the session notice. Enter your own key only in the masked Massive
   field and select **Connect**. A successful reference lookup confirms
   connection. Historical access depends on your plan.
3. Enter NVDA or another supported non-pilot ticker and a recent completed
   month within your subscription. Select **Review request**.
4. Check the listing, inclusive dates, daily unadjusted bars and destination.
   Select **Download and save** once.
5. Watch the page and row counts. Compare requested and observed dates,
   coverage and missing sessions. Record gaps even if the operation succeeded.
6. Under **Saved data**, select the new entry. Compare the chart and OHLCV
   table. Choose **Export Parquet** and confirm a file arrives. Record
   the row count and Parquet SHA-256 from **Data lineage**.
7. Run the stop command below, then repeat the start command and reload.
   Confirm **Disconnected**, reopen the same result and export again.
   Check that a new live request requires a key. Stop before the demo.

Start or recreate the live service with

```sh
docker compose -p drift-u12-review -f compose.web.yaml up --build --wait
```

Stop it while keeping the volume with

```sh
docker compose -p drift-u12-review -f compose.web.yaml down
```

## Step 8 · failure and recovery checks · about two minutes

Use a separate synthetic workspace. Start it with

```sh
docker compose -p drift-u12-fixture -f compose.web.yaml -f compose.web.fixture.yaml up --build --wait
```

Refresh the page and verify **Offline fixture** before continuing.

| Try | Expected result |
| --- | --- |
| Connect with `demo-invalid`, then `demo-denied` | Key rejected, then reference access denied |
| Connect with `demo-connect` and download NVDA for January 4–5, 2025 | Weekend range, zero rows, empty coverage |
| Download SPY for January 2–31, 2025 | Cancel during the rate wait. No saved SPY result appears |
| Download NVDA for January 2–31, 2025 | Stop after one page using the command below. Restart the fixture, reload, reconnect and select **Resume**. Expect 20 rows across two pages |

Stop the fixture during the interruption and again after the review with

```sh
docker compose -p drift-u12-fixture -f compose.web.yaml -f compose.web.fixture.yaml down
```

If the second page finishes before shutdown, start another attempt.
Only the live run counts toward provider acceptance. Record the
[decision](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/U12_RECEIPT.md#sid-review) without attaching keys or private files.
