# Five-minute Drift review

Sid owns the [eight release checks](https://github.com/ranasid17/drift-quant/issues/43).
Allow extra time for the first build, provider waits and restarts. Start
Docker Desktop and run commands from the repository root. Record the
revision with `git rev-parse HEAD`. See the [candidate receipt](U12_RECEIPT.md)
and [port and storage help](../README.md#troubleshooting-and-tested-hosts).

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
   table. Choose **Download Parquet** and confirm a file arrives. Record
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
[decision](U12_RECEIPT.md#sid-review) without attaching keys or private files.
