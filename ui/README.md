# Local download workspace

Set up Python 3.15.2 and install the foundation dependencies and the separate web server dependency from the repository root.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: --require-hashes -r requirements.lock
python -m pip install --only-binary=:all: --require-hashes -r ui/requirements-ui.lock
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
