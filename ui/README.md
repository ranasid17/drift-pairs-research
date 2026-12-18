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

The UI displays simulations. The service does not connect to a provider or accept credentials. Saved downloads are empty at this stage. `GET /health` reports liveness, `GET /api/v1/session/bootstrap` starts an anonymous browser session, `GET /api/v1/datasets` returns the empty library, and `POST /api/v1/session/disconnect` invalidates the session after origin and token verification. The pilot preview uses the fixed accepted artifact ID and accepts XOM or XLE. Choose raw or split-adjusted prices in the pilot chart. Adjusted prices use verified pilot split factors through the last saved session. Volume remains unadjusted. The adjusted view is unavailable if the required pilot files fail verification. Errors return safe JSON.

Run the service integration checks separately from the foundation offline harness, which blocks loopback connections.

```sh
python -m unittest discover -s ui/tests -p test_service.py -v
```

## U04 provider adapter

Install the project in the same environment with `python -m pip install --no-deps --no-build-isolation .`. `ui.provider_adapter.DailyProvider` accepts an explicit in-memory `Credential` and requires `online=True`. `DailyRequest` takes one ticker and inclusive `date` bounds. `resolve` verifies the provider reference and `fetch` returns the resolved instrument and the existing transport's complete sanitized page chain. Pass `on_page` to receive verified pages. The host is fixed to `api.massive.com`; daily aggregate requests explicitly set `adjusted=false`. Credentials are never loaded from the environment by this adapter.

The reference policy accepts active US USD common stocks and ETFs with a primary exchange in XNYS, XNAS, XASE, ARCX, BATS, IEXG, or MEMX. Other exchanges are rejected pending explicit validation. It accepts ticker punctuation such as `BRK.B` and `BRK-B`. This is an adapter contract only. The web service does not dispatch provider requests.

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
The current UI has no credential or frozen-preview source for starting live
jobs. The release roadmap supplies those in subsequent tickets.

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
