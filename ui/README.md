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
