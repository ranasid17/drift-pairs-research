# OpenMarketKit

Formerly Drift · Local market data for quantitative research · Apache-2.0

[Five-minute walkthrough](CONTRIBUTING.md#try-the-offline-example) · [Contribute](CONTRIBUTING.md) · [Security](SECURITY.md) · [Project history](docs/HISTORY.md) · [MVP roadmap](https://github.com/ranasid17/openmarketkit/issues/170)

Download daily market data from Massive, inspect coverage and charts, and export results from a local browser workspace. Use up to 20 stock or ETF tickers per request, or review options for a single underlying ticker.

## Try the offline example from source

Build the current checkout with `docker compose -f compose.web.yaml up --build --wait`.
The initial build requires network access. Open http://127.0.0.1:8765, choose **Import**
and select **Try synthetic example**. No provider key is required.

In A, eight selected contract-days yield five prices. One successful response is empty,
one request is denied and one is interrupted. Open **Saved data** and choose synthetic B.
The January 3 put at 100 now has a price and the January 2 call at 95 closes at $6.15
instead of $6.10. The prices-only example shows five rows with unknown expected coverage.

To try local files, download the templates from Import or choose a Drift options ZIP.
Review source lines before saving. Originals and rejected rows stay in the local library.
See [CSV conventions and limits](docs/OPTIONS.md).

## Desktop preview (Drift beta.4)

The current source includes a new identity and guided options form. The archived preview uses Drift launchers. Stop any previous service before switching versions. Both use the same local library. See [migration and backup](docs/OMK_BASELINE.md).

[Windows x64 ZIP](https://github.com/ranasid17/openmarketkit/releases/download/v0.1.0-beta.4/Drift-0.1.0-beta.4-Windows-x64.zip) · [Apple Silicon Mac ZIP](https://github.com/ranasid17/openmarketkit/releases/download/v0.1.0-beta.4/Drift-0.1.0-beta.4-macOS-arm64.zip) · [Release notes and checksums](https://github.com/ranasid17/openmarketkit/releases/tag/v0.1.0-beta.4)

1. Install and start Docker Desktop for [Windows](https://docs.docker.com/desktop/setup/install/windows-install/) or [Mac](https://docs.docker.com/desktop/setup/install/mac-install/).
2. Stop any previous copy of Drift and extract the entire ZIP. Open the folder and double-click **Start Drift.bat** on Windows or **Start Drift.command** on Mac.
3. When the browser opens, enter your own Massive key for new downloads. Reopen **Saved data** without connecting. When finished, disconnect and double-click **Stop Drift**.

See the [five-minute demo](docs/U12_DEMO.md), [coverage and access limits](docs/UI_LIMITATIONS.md) and [options guide](docs/OPTIONS.md). Native checks for the preview are tracked for [Mac](https://github.com/ranasid17/openmarketkit/issues/126) and [Windows](https://github.com/ranasid17/openmarketkit/issues/95).

The [foundation milestone](https://github.com/ranasid17/openmarketkit/milestone/1)
covers the separate XOM/XLE pilot. Its [owner acceptance](https://github.com/ranasid17/openmarketkit/issues/1)
applies to daily data for December 9, 2024 through December 8, 2026.
New UI downloads carry no pilot acceptance. See the
[foundation plan](docs/DRIFT_DATA_FOUNDATION_PLAN.md) and [contracts](docs/CONTRACTS.md).

## Run the download UI with Docker

Start Docker Desktop in Linux container mode. From the repository root, use
a terminal with Docker Compose available. The first build needs internet
access for the pinned Python image and dependencies. Docker supplies Python.

```sh
docker compose -p drift-web -f compose.web.yaml up --build --wait
```

Wait for **Healthy**, then open [OpenMarketKit](http://127.0.0.1:8765). Use that exact
address because OpenMarketKit checks the host and browser origin. Browse Saved data
without a key. For a new download, enter your Massive key in the browser,
connect, review a ticker and dates, then choose **Download and save**.
Disconnect to clear the key. Use **Export Parquet** to copy a saved file
to the host. Paths shown under `/workspace` are inside Docker.

Stop the service from the same directory.

```sh
docker compose -p drift-web -f compose.web.yaml down
```

Run the first command again to reopen the same library. Compose keeps jobs
and datasets in the named volume `drift-web_downloads`. Avoid `down -v`,
which deletes the volume. If interrupted, reconnect and select **Resume**.
Keep the key out of build files, environment variables and shell commands.

The web service publishes only on IPv4 loopback and uses a Docker bridge
for outbound provider requests. The separate [offline CLI](docs/DOCKER_DELIVERY.md)
keeps networking disabled. The web process runs as UID/GID 10001 with a
read-only image, temporary storage in `/tmp` and a writable `/workspace`.

### Try recovery without a provider account

Stop the regular service first. The demo uses a separate project and volume.
Use the same two files for every demo command.

```sh
docker compose -p drift-web-demo -f compose.web.yaml -f compose.web.fixture.yaml up --build --wait
```

Open or refresh [OpenMarketKit](http://127.0.0.1:8765). Check for **Offline fixture**,
connect with `demo-connect` and download NVDA for January 2–31, 2025.
To interrupt the six-second second page, run the following as soon as
one page arrives.

```sh
docker compose -p drift-web-demo -f compose.web.yaml -f compose.web.fixture.yaml down
```

Start the demo again, reload, reconnect and resume. Expect 20 synthetic
rows. Stop and start once more and open NVDA without connecting. Use the
demo shutdown command above when finished.

### Troubleshooting and tested hosts

- **Port occupied** — stop the other service or prefix the launch command
  with `DRIFT_WEB_PORT=8770` and open http://127.0.0.1:8770.
- **Missing storage or empty library** — run `docker volume ls` and check
  the project name. The demo uses `drift-web-demo_downloads`. Check the
  `-p` option. Use the original
  project and Docker context. Compose creates a new empty volume if the
  original is absent. No host folder needs to be created.
- **Unhealthy startup** — check `docker compose -p drift-web -f compose.web.yaml logs web`
  for port or workspace errors. For the demo, use `-p drift-web-demo` and both files.

| Host | Web verification |
| --- | --- |
| Apple silicon Mac, Docker Desktop 4.102.0, Linux arm64 engine 29.10.1, Compose 5.8.1 | Chrome startup, fixture recovery and saved data export |
| Other hosts | Browser workflow unverified |

## Native CLI setup

Requires Python 3.15. On macOS, create an isolated Conda environment from the
repository root:

```sh
conda create -n drift -c conda-forge python=3.15.2 pip
conda activate drift
python -m pip install --only-binary=:all: --require-hashes -r requirements.lock
PIP_NO_INDEX=1 python -m pip install --no-deps --no-build-isolation .
drift-data --help
drift-data validate-config --config configs/data_v1.toml
python scripts/check_offline.py
```

Dependency bootstrap above uses the package index. Installation of this project
and the test suite are offline. No API key is required for offline commands or
tests. The explicit `doctor --online` command uses the existing subscription. The test harness rejects socket connections and DNS in Python, including
subprocesses. It is a regression guard, not an OS-level firewall; Docker network
isolation is tested in D11.

Configuration is strict v1 TOML. It supports exactly XOM/XLE in USD. Storage
paths are relative to the config file; validation creates no directories and
prints no private path or configuration values. `--help` and `--version` are
offline. The [D1 transport library](docs/PROVIDER_TRANSPORT.md) requires an
explicit online opt-in. [Doctor](docs/DOCTOR.md) performs bounded live feasibility
probes through durable raw storage. CLI errors use exit 2 for invalid contracts/config.

The lock includes runtime and build dependencies, pinned with hashes covering
release wheels for supported platforms. Refresh it deliberately by resolving
the pinned top-level requirements with `pip install --dry-run --ignore-installed
--report resolution.json setuptools==80.9.0 wheel==0.45.1 jsonschema==4.25.1 exchange-calendars==4.13.3`,
reviewing transitive versions, and recording the release wheel SHA-256 values
from PyPI. CI uses the checked-in lock rather than resolving afresh. Platform
verification is recorded in the [historical status log](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/STATUS.md).

Human owner: @ranasid17. A Codex agent claims one ready ticket and records its
branch and evidence. Start with the repository issue's acceptance criteria.
Do not start models, signals, portfolios or backtests in this phase.


D2 evidence can be reassessed offline with `drift-data review-probes --config
configs/data_v1.toml --probe PROBE_ID [--probe FOLLOWUP_ID]`. See
[the doctor contract](docs/DOCTOR.md) and [D2 acceptance review](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/D2_ACCEPTANCE_REVIEW.md).
The selected source is a scheduled minute-bar boundary proxy; official auction
prices and full dataset readiness are not established by sampled diagnostics.


D4 supports offline `plan-fetch` and explicit-online `fetch`, daily-first with
independent minute plans. See [acquisition commands and failure behavior](docs/ACQUISITION.md).
`fetch --plan PLAN_ID` is an offline cache read unless `--online` is supplied;
resume and refresh are explicit. No normalized/return-ready dataset is claimed.


## Offline normalization (D5)

`drift-data normalize --config configs/data_v1.toml --acquisition ACQUISITION_ID`
builds a partial Parquet artifact from verified local D4 evidence. Add explicit
`--minute-acquisition ID` options to use preserved minute samples. It makes no
provider requests and keeps unavailable regular-session prices explicit.
See [NORMALIZATION.md](docs/NORMALIZATION.md) for schemas, timestamp conventions,
reproduction and failure behavior, and [D5 acceptance](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/D5_ACCEPTANCE_REVIEW.md)
for the real XOM/XLE coverage and limitations. At this stage `dataset_ready` stays false.


Daily-return derivation is offline: use `drift-data derive-returns --config
configs/data_v1.toml --normalization D6_NORMALIZATION_ID`. It creates separate
daily price, adjacent total-return and aligned XOM/XLE tables from saved D6 data.
See [DAILY_RETURNS.md](docs/DAILY_RETURNS.md) for formulas, gaps, lineage and local
commands. These partial artifacts retain `dataset_ready=false` before separate D8 audits.

Audit saved D7 data with `drift-data audit --config configs/data_v1.toml --dataset
D7_DATASET_ID`. Add `--require-ready` to fail with exit 5 when aligned daily-return
readiness is blocked, or select a named capability. JSON/CSV reports remain local
under `configs/reports/<dataset_id>/<audit_id>/`. See [QUALITY_AUDIT.md](docs/QUALITY_AUDIT.md)
for evidence, separate daily/minute gates and historical pilot findings.

Render a saved audit with `drift-data report --config configs/data_v1.toml
--dataset D7_DATASET_ID --audit AUDIT_ID`. Open its printed `index_path` in a browser;
all styling and evidence navigation work locally. The HTML preserves readiness
blockers and does not rerun the audit or calculate returns. See
[HTML_REPORT.md](docs/HTML_REPORT.md) for storage, safety and reproduction commands.

D10 adds offline `reproduce`, revision `diff`, private local `export` and portable
`replay` commands. See [offline reproduction](docs/OFFLINE_REPRODUCTION.md) for
commands, exact logical/physical comparison contracts and failure behavior.

D11 container commands and offline/online boundaries are documented in
[Docker delivery](docs/DOCKER_DELIVERY.md). Actual architecture verification is
required; an image definition alone does not establish Docker acceptance.

See the [D12 handoff](docs/D12_FOUNDATION_HANDOFF.md) for the native verifier,
the [pilot resolution](docs/PILOT_ACCEPTANCE_RESOLUTION.md) for the scope of
the evidence, and the [closed tracker](https://github.com/ranasid17/openmarketkit/issues/1)
for the final owner decision. The original audit flags remain available.
