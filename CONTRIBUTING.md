# Contributing to OpenMarketKit

Fork the repository, clone your fork, and branch from main. Use your own GitHub account. The maintainer's app, private configuration and project board access are unnecessary. Contributions follow the [Apache license](LICENSE) and [code of conduct](CODE_OF_CONDUCT.md). Keep examples synthetic. Never attach raw provider responses, licensed exports, keys or personal paths.

## Try the offline example

From the repository root with Docker Desktop running, start a separate demo workspace. First build requires network access. Stop any other service on port 8765.

```sh
docker compose -p omk-example -f compose.web.yaml -f compose.web.fixture.yaml up --build --wait
```

1. Open http://127.0.0.1:8765/ and confirm **Offline fixture** before entering `demo-connect`.
2. Choose Options, XLE, December 2–3, 2025. Find listings. Select December 5 and 19, both sides, and set both strike bounds to 90.
3. Review four contracts and eight requests. Download, disconnect and open Saved data. Inspect the December 3 put. Six bars and two empty responses show why successful requests and prices are different counts.
4. Export the options ZIP and restart to check offline reopening. This fixture differs from the [planned comparison example](docs/OMK_BASELINE.md).

```sh
docker compose -p omk-example -f compose.web.yaml -f compose.web.fixture.yaml down
```

## Development

Use Python 3.15 in a clean virtual environment. From the repository root run these commands with that interpreter. Dependency installation uses the network.

```sh
python -m pip install --only-binary=:all: --require-hashes -r requirements.lock -r ui/requirements-ui.lock
python -m pip install --no-index --no-deps --no-build-isolation .
python scripts/check_offline.py
python -m unittest discover -s ui/tests
```

Reinstall after package edits. The UI tests bind loopback. For browser checks install Chrome, playwright-core and axe-core using Node in a separate tools directory. Set NODE_PATH to its node_modules and PYTHON to your virtual environment interpreter. Run `node ui/tests/options.cjs` and `node ui/tests/accessibility.cjs`. Open [the layout examples](docs/WORKSPACE.html) locally with the checkout intact.

| Environment | Scope |
|---|---|
| macOS Apple Silicon | Docker preview and Python development. New release assets require fresh native checks |
| Windows x64 | Docker Desktop Linux containers. Native preview acceptance pending |
| Linux | Python CI and Docker builds. No desktop installer |

## Choosing work

See the [roadmap](https://github.com/ranasid17/drift-pairs-research/issues/170). Good small contributions include a fictional late listing for #160, clearer CSV examples for #154 and keyboard review of #166. Discuss larger changes before implementation. Keep the data foundation separate from strategy code.

Open a draft against main or a predecessor branch. Describe behavior, tests and outstanding limits. Reference the issue and include synthetic desktop and narrow views for UI changes. In a stack, link predecessors, keep each diff focused and retarget in order. Maintainers manage labels, project fields, required checks and final review. See [historical pilot acceptance](docs/PILOT_ACCEPTANCE_RESOLUTION.md) for the original scope.
