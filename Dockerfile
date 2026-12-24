# The multi-platform index and per-platform digests are recorded in docker/base.json.
FROM scratch AS context-audit
COPY . /

FROM python:3.15.2-slim-bookworm@sha256:498829c717b1e59fc42f0e7865eafe4e04ca0f70a3769d4ae70ba218df54507c AS base
# Arrow's C++ runtime is an explicit OS dependency; never silently float its version.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libstdc++6=12.2.0-14+deb12u1 \
    && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONNOUSERSITE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 PATH="/opt/venv/bin:$PATH" HOME=/tmp

FROM base AS build
WORKDIR /build
COPY requirements.lock requirements.txt pyproject.toml README.md LICENSE ./
RUN python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock
COPY src/drift_data ./src/drift_data
COPY scripts/check_dependency_inventory.py ./scripts/check_dependency_inventory.py
RUN PIP_NO_INDEX=1 python -m pip install --no-cache-dir --no-deps --no-build-isolation . \
    && python scripts/check_dependency_inventory.py --installed \
    && python -m pip check \
    && python -c "import pyarrow, numpy; import drift_data.cli"

FROM base AS runtime
COPY --from=build /opt/venv /opt/venv
COPY docker/config.toml /work/config.toml
RUN mkdir -p /work/data /work/reports /work/replay \
    && chown -R 10001:10001 /work
ENV PIP_NO_INDEX=1
WORKDIR /work
USER 10001:10001
ENTRYPOINT ["drift-data"]
CMD ["--help"]

# Test-only target; these source/fixture files do not enter the production image.
FROM runtime AS verification
COPY --from=build /build/src /verify/src
COPY --from=build /build/requirements.lock /build/pyproject.toml /build/README.md /build/LICENSE /verify/
COPY tests /verify/tests
WORKDIR /verify
ENV PYTHONPATH=/verify/tests/offline_guard:/verify/tests
ENTRYPOINT ["python", "-m", "unittest"]
CMD ["test_reporting", "test_reproduction", "-v"]

FROM build AS web-build
COPY ui/requirements-ui.lock ./
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements-ui.lock \
    && python -m pip check

FROM base AS web
COPY --from=web-build /opt/venv /opt/venv
WORKDIR /app
COPY ui/imports.py ui/app.py ui/options.py ui/connection.py ui/download_store.py ui/jobs.py ui/library.py ui/provider_adapter.py ./ui/
COPY ui/imports.js ui/workspace.css ui/index.html ui/options.js ui/connection.js ui/library.js ui/coverage.js ./ui/
RUN install -d -m 0700 -o 10001 -g 10001 /workspace
USER 10001:10001
STOPSIGNAL SIGINT
ENTRYPOINT ["python", "-c", "from ui.app import main; raise SystemExit(main(container=True))", "--workspace-root", "/workspace"]

FROM runtime AS production
