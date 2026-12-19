# Local download workspace

Set up Python 3.15.2 and install the foundation dependencies and the separate web server dependency from the repository root.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: --require-hashes -r requirements.lock
python -m pip install --only-binary=:all: --require-hashes -r ui/requirements-ui.lock
python -m pip install --no-deps --no-build-isolation .
mkdir -p "$HOME/drift-workspace"
```

Start the local service from the repository root.

```sh
python ui/app.py --workspace-root "$HOME/drift-workspace" --pilot-root "$PWD"
```

Open the printed URL. The pilot root is optional and points to a checkout containing the accepted local pilot data. With no pilot data the workspace and simulated download flow remain available. Press Ctrl-C to stop. Use `--port` to choose a different local port.

## U07 connection and request review

The launch command above opens the production connection form on loopback.
Enter your own Massive key only in the masked browser field. Connect checks
one AAPL reference record. A successful check establishes reference access.
Historical entitlements depend on the plan and requested dates. The pilot
viewer works offline. The separate simulation at the bottom uses sample data.

### Offline review

Use a dedicated temporary workspace from the repository root with the
environment above. Open the URL printed by the service.

```sh
u07_workspace=$(mktemp -d /tmp/drift-u07.XXXXXX)
python ui/app.py --workspace-root "$u07_workspace" --port 8769 --fixture
```

1. Confirm the Offline fixture banner. Try `demo-invalid` for a rejected key,
   `demo-denied` for denied reference access, `demo-offline` for an unavailable
   provider or `demo-limit` for a rate limit.
2. Connect with `demo-connect`. Refresh and confirm the session stays connected.
   Look up `spy` for an ETF or `BRK.B` for a common stock. Try `TEST` for an
   unsupported instrument or `ZZZZ` for an unknown symbol.
3. Enter NVDA and reverse the dates to see the validation error. Review
   January 2–31, 2025. Verify the resolved listing, inclusive dates, daily
   unadjusted convention and local Parquet destination.
4. Disconnect, reconnect and restart the service. Confirm a fresh connection
   is required after restart. Use Ctrl-C to stop it.
5. Repeat the fixture command with `--fixture-idle-seconds 15` to observe
   expiration after a short idle period. The production timeout is 30 minutes.

The fixture accepts only synthetic keys and uses an in-memory adapter.
An explicit production lookup uses the fixed Massive reference endpoint with
a single attempt and a ten-second transport deadline. Each new lookup observes
the shared workspace rate ledger and invocation lock. The last verified symbol
is cached in the session. Default dates span 30 calendar days ending on the
previous completed XNYS session in New York. A preview expires after ten minutes.
The number of future historical pages is unknown until acquisition.

The key is cleared from the form on submission. Only the local service holds
the credential for the session. Disconnect and idle expiry clear it and request
cancellation of active work. In-flight requests can finish at a safe boundary.
The browser persists only the theme preference in local storage. A session
cookie and CSRF token protect mutations. Restart requires a new key.

U08 connects the session preview to the worker for explicit submissions. The foundation source fingerprint is unaffected by UI-only changes.

Run the service integration checks separately from the foundation offline harness, which blocks loopback connections.

```sh
python -m unittest discover -s ui/tests -p test_service.py -v
```

## U04 provider adapter

Install the project in the same environment with `python -m pip install --no-deps --no-build-isolation .`. `ui.provider_adapter.DailyProvider` accepts an explicit in-memory `Credential` and requires `online=True`. `DailyRequest` takes one ticker and inclusive `date` bounds. `resolve` verifies the provider reference and `fetch` returns the resolved instrument and the existing transport's complete sanitized page chain. Pass `on_page` to receive verified pages. The host is fixed to `api.massive.com`; daily aggregate requests explicitly set `adjusted=false`. Credentials are never loaded from the environment by this adapter.

The reference policy accepts active US USD common stocks and ETFs with a primary exchange in XNYS, XNAS, XASE, ARCX, BATS, IEXG, or MEMX. Other exchanges are rejected pending explicit validation. It accepts ticker punctuation such as `BRK.B` and `BRK-B`. This is an adapter contract only. The web service uses reference lookups for connection and validation.

Run the synthetic demonstration and adapter tests without network access. The fixtures exercise `AAPL`, `XOM`, `BRK.B`, `BRK-B`, and invalid symbols.

```sh
python ui/tests/provider_demo.py
python -m unittest discover -s ui/tests -p test_provider_adapter.py -v
```

## U05 fixture publication

From the repository root, run `PYTHONPATH=. python ui/tests/download_demo.py --workspace /tmp/drift-u05-demo`. The output identifies a synthetic Parquet artifact and its coverage. Its five rows close at 101 on January 2, 3, 6, 7, and 10, 2025. January 8 is deliberately missing. January 9 was a market closure. The `downloads/v1` catalog is registered after the verified artifact is published. The library UI continues to show the U03 shell until later integration.

## U06 durable jobs

From the repository root, using the same Python 3.15 environment with the locked
dependencies and installed Drift package:

```sh
u06_workspace=$(mktemp -d /tmp/drift-u06-demo.XXXXXX)
python -m ui.tests.jobs_demo --workspace "$u06_workspace"
```

1. Watch one page and one row register before a simulated 429. The retry timer
   starts at about 30 seconds. A duplicate request returns the same job ID.
   A separate request reports `JOB_BUSY`.
2. The fixture cancels that job during its wait. Its status reads `cancelled`
   with one checkpointed page and no dataset ID.
3. A child exits while requesting page two. The restarted worker shows
   `interrupted` with the same job ID and one saved page. Explicit resume uses
   a fresh synthetic key and makes only the page-two request.
4. The resumed job reports `completed`, two pages and two rows. Verify the
   printed Parquet path. The rows are for January 2 and 6, 2025, both with a
   close of 101. January 3 is missing and coverage is `partial`.

The fixture leaves its files in the printed temporary directory for inspection.
Delete that specific directory after review to remove the fixture output.

| State | Next states |
|---|---|
| `queued` | `running`, `cancel_requested`, `interrupted`, `failed` |
| `running` | `waiting_for_rate_limit`, `cancel_requested`, `interrupted`, `failed`, `completed` |
| `waiting_for_rate_limit` | `running`, `cancel_requested`, `interrupted`, `failed` |
| `cancel_requested` | `cancelled` at a safe boundary, or `interrupted` after process loss |
| `interrupted` | `queued` on explicit resume with verified checkpoints and a fresh credential |
| `cancelled`, `failed`, `completed` | Terminal |

Example status from a saved interrupted job:

```json
{
  "job_id": "0123456789abcdef0123456789abcdef",
  "state": "interrupted",
  "completed_pages": 1,
  "observed_rows": 1,
  "requests_reserved": 3,
  "retry_after_seconds": null,
  "error": null,
  "dataset_id": null,
  "coverage": null
}
```

Jobs and checksummed checkpoints live in `downloads/v1/jobs/jobs.sqlite3`.
The workspace worker lock prevents two service processes from owning that
database. The existing provider invocation lock and shared dispatch ledger
coordinate requests with the foundation CLI when both use the same workspace
root. Each actual dispatch reserves an attempt, including retries and requests
interrupted in flight. Resume retains that attempt count and gets a new bounded
execution deadline. Status uses observed page and row counts. Coverage is only
available after publication.

Cancellation wakes retry waits and takes effect after any in-flight request
reaches a safe boundary. Once publication starts, it proceeds to its catalog
commit. A process exit during publication leaves an interrupted job. Explicit
resume reuses the saved page chain and retries U05 publication against the same
content-addressed dataset. The job becomes completed only after U05 returns.
Interrupted jobs remain idle until explicitly resumed. A failed job needs a
new submission. U06 adds the protected job endpoints to the local service.
The download form now submits validated requests to the worker.

The shared transport source changes the foundation acquisition fingerprint
and provider-doctor implementation hash. Existing accepted artifacts and
offline replay remain readable. Legacy in-flight acquisition plans and doctor
probes that require their original implementation must resume with the earlier
revision. No accepted artifacts are migrated or rewritten.

Run the focused tests to reproduce failures such as busy submissions, retry
exhaustion, deadline exhaustion, invalid checkpoints and a catalog failure.

```sh
python -m unittest discover -s ui/tests -p test_jobs.py -v
```

## U08 download and save

Connect a Massive key in the local browser, resolve a ticker and review the
inclusive dates. Select **Download and save**. The status shows received pages
and rows, followed by requested and observed dates, coverage, missing sessions
and the local Parquet path. Prices are vendor daily bars, unadjusted.

For offline review use the fixture launch above, connect with `demo-connect`,
choose NVDA and January 2–31, 2025, then select **Review request** and
**Download and save**. The synthetic result contains 20 rows. The Parquet file
and sanitized source pages are written below the displayed workspace path.
Fixture data is synthetic and is not a live-provider receipt. Saved datasets can be reopened and exported from the library. Keep the workspace private.

Live acceptance requires Sid to enter his own key locally and download one
non-pilot ticker for approximately one month. Record requested and observed
dates, page count, row count and the local artifact location without publishing
the key or raw private dataset. The live acceptance gate remains open until
that check succeeds.

## U09 saved datasets

Open Drift with your existing workspace root and select a ticker under Saved
data. Search matches a full or partial ticker across the catalog. Results are ordered
by acquisition time, newest first. Use More datasets to see the next results and
Clear to show all tickers again. Unavailable downloads remain visible when their
verified catalog metadata matches.
The result shows the requested and observed ranges, coverage and missing
sessions. The chart shows the entire saved range, and missing sessions break the line.
Point to a session or use the Inspect session slider with the arrow keys, Home
and End. The chart updates the OHLCV values and highlights the matching row.
Scroll the table to see all saved bars and use the headings to sort it.
Export Parquet downloads the verified artifact. The completed download also
offers Open saved result and Export Parquet for that specific dataset. Data lineage includes the
source page count, timestamp contract and Parquet SHA-256. A key is unnecessary
for browsing after restart.

To review synthetic gapped data from the repository root:

```sh
u09_workspace=$(mktemp -d /tmp/drift-u09.XXXXXX)
PYTHONPATH=. python ui/tests/download_demo.py --workspace "$u09_workspace"
python ui/app.py --workspace-root "$u09_workspace" --fixture --port 8769
```

Choose AAPL under Saved data. Five close values are 101 and January 8, 2025
is missing. Compare the chart and table, download Parquet, and restart the
service with the same workspace to reopen it. The fixture is synthetic.

## U10 cancellation and recovery

Use a dedicated synthetic workspace. Keep the same shell and workspace for the restart.

```sh
u10_workspace=$(mktemp -d /tmp/drift-u10.XXXXXX)
python ui/app.py --fixture --fixture-slow --workspace-root "$u10_workspace" --port 8769
```

1. Open http://127.0.0.1:8769 and connect with `demo-connect`. Review and
   download SPY for January 2–31, 2025. Reload during the 15-second rate
   limit. Check progress, search Saved data, then cancel.
2. Download NVDA for the same dates. Cancel during the six-second second
   page. Cancellation stays pending until the request finishes. Disconnect
   also requests cancellation. Neither action removes prior results. Once
   saving begins, cancellation is unavailable.
3. Start NVDA again. After one page, press Ctrl-C and wait for shutdown.
   Repeat just the Python command and reload. Select **Connect to resume**,
   enter `demo-connect`, then **Resume**. Check for 20 rows across two pages
   and one saved dataset. Editing the form only affects new requests.
   If verification fails, review a new request instead.

For an automated run, use Node.js, Chrome and Playwright Core in addition
to the UI environment. From the repository root, with that environment active:

```sh
tools=$(mktemp -d /tmp/drift-browser.XXXXXX)
npm install --prefix "$tools" --ignore-scripts playwright-core@1.66.1
NODE_PATH="$tools/node_modules" node ui/tests/recovery.cjs
```

The script starts its own fixture on loopback, kills and restarts the process,
checks Parquet dates and catalog entries, then tests an orderly shutdown and
a corrupted checkpoint in its temporary workspace. Set `SCREENSHOTS` to an
output directory to capture the three review states. No live key is needed.

## Review session coverage

Start with a disposable workspace and the offline fixture.

```sh
coverage_workspace=$(mktemp -d /tmp/drift-coverage.XXXXXX)
python ui/app.py --fixture --workspace-root "$coverage_workspace"
```

Connect using `demo-connect` and request AMD for January 4, 2024 through
December 18, 2026. The synthetic result shows 501 of 743 scheduled sessions.
The timeline and range summary show 241 missing sessions before the first
bar and one after the last bar. Expand **Exact missing dates** for all 242
dates. Select the saved AMD result to check the same timeline in Saved data.
The fixture reproduces the live review pattern using synthetic prices.

For the automated Chrome check, install Playwright Core as in the U10
instructions and run `NODE_PATH="$tools/node_modules" node ui/tests/coverage.cjs`.
With `SCREENSHOTS` set to an output directory, the script saves desktop and
narrow dark screenshots. Set `BEFORE_REF` to the commit before the coverage
change to also capture the original download result.

## Recover a temporarily unavailable download status

If a status request fails, Drift checks again after 1, 2, 4 and 8 seconds.
Each job request has a ten-second timeout. **Check status** starts another
bounded check if the service stays unavailable. Starting a second download
is disabled while the first outcome is uncertain. If cancellation cannot
be confirmed, Drift checks the worker and offers Cancel again if still active.

The tab remembers an opaque job ID or submission identifier until the outcome
is known. The identifier lets a reload find an already completed submission
without repeating the download. If session storage is unavailable, this
identifier survives only while the page stays open. Active and interrupted
jobs remain discoverable from the workspace after reload.

For an offline browser check with the U10 Playwright setup, run
`NODE_PATH="$tools/node_modules" node ui/tests/status_recovery.cjs`.
The check drops responses after submission and cancellation, simulates
a transient failure and a sustained outage, and verifies the final catalog.


## Accessibility fixture check

The skip link and each view's heading provide keyboard entry points. After
reviewing a request, press Tab to reach Download and save. When a download
finishes, use Open saved result and Tab through the actions, coverage and
session slider. The chart announces the selected session when the slider
changes. The table provides all saved bars and keeps the dates visible when
you scroll sideways.

Run the synthetic accessibility check with Node, Chrome, Playwright Core and
axe-core:

```sh
a11y_tools=$(mktemp -d /tmp/drift-a11y.XXXXXX)
npm install --prefix "$a11y_tools" --ignore-scripts playwright-core@1.66.1 axe-core@4.11.1
NODE_PATH="$a11y_tools/node_modules" node ui/tests/accessibility.cjs
```

This checks both themes, a 320 CSS pixel viewport, 200% text size, keyboard
and emulated touch, plus the browser's accessibility tree. For a spoken
screen-reader check, repeat the workflow with VoiceOver or NVDA and listen
for focus, validation errors, recovery and the selected bar's values.
