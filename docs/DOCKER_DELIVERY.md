# Docker delivery (D11)

The image runs the installed `drift-data` CLI and the same locked package used
natively. It adds no data transformations, provider history or readiness waiver.
The default Compose service has no network. Building images may download the
pinned public base, pinned C++ runtime and hash-locked Python wheels; runtime
provider access is a separate explicit operation.

## Local use

Docker Engine/Desktop with Compose v2 must already be available. The agent found
no Docker runtime on the owner's Mac at implementation start and did not install
one. D12 subsequently exercised local macOS arm64 Docker and full saved-market-data
parity successfully; see [D12 ACCEPTANCE REVIEW](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/D12_ACCEPTANCE_REVIEW.md) for actual image/tool identities.

Use the existing Conda environment and prepare a private host-owned workspace:

```sh
cd /Users/sidrana/Projects/drift
conda activate drift
PIP_NO_INDEX=1 python -m pip install --no-deps --no-build-isolation .
python scripts/docker_prepare.py

docker compose --env-file configs/docker-work/.env build offline
docker compose --env-file configs/docker-work/.env run --rm offline --help
docker compose --env-file configs/docker-work/.env run --rm offline \
  validate-config --config /work/config.toml
```

The setup script writes only nonsecret UID/GID and workspace location into a
private `.env`, with private data/reports/replay directories. Compose runs as the
same non-root UID/GID so private host files remain readable without chmodding
credentials or running a root initializer. Reusing a mismatched, public,
symlinked, root-owned or unrelated workspace fails closed. Existing immutable
artifact directories cannot become workspaces. No existing user environment or
Docker installation is changed.

| Host location | Container location | Access |
| --- | --- | --- |
| docker/config.toml | /work/config.toml | Read-only relative-path configuration |
| configs/docker-work/data | /work/data | Writable data, SQLite catalog, locks and staging |
| configs/docker-work/reports | /work/reports | Writable persistent reports/replay workspaces |
| configs/docker-work/replay | /work/replay | Read-only portable input bundles |
| Temporary memory filesystem | /tmp | Writable, noexec/nosuid, 256 MiB |

Container removal does not remove bind-mounted outputs. The root filesystem is
read-only, capabilities are dropped, privilege escalation is disabled, PID count
is bounded and no ports are published. The image itself defaults to UID/GID
10001; Compose maps to the prepared host owner. Direct `docker run` callers must
provide equivalent non-root identity, mounts and restrictions.

## Replay private saved inputs

Export a D10 bundle locally using OFFLINE_REPRODUCTION.md, then copy that bundle
into `configs/docker-work/replay/bundle`. Keep its private permissions; the mapped
UID reads it without broadening access. Do not upload market data to CI.

```sh
docker compose --env-file configs/docker-work/.env run --rm offline \
  replay --bundle /work/replay/bundle --output /work/reports/replayed
```

Replay verifies the read-only bundle, makes a separate writable working copy and
reconstructs its selected catalog before rebuilding. This matters because the
current Store keeps mutable catalog/lock state alongside raw data: mounting its
whole active data root read-only is not a supported direct `reproduce` workflow.
Use the read-only bundle plus writable replay destination instead. Do not mount
QUSA or the original acquisition store writable just to run acceptance.

The printed reproduction identity locates result.json and rebuilt tables under
`configs/docker-work/reports/replayed/reports/<dataset>/reproductions/<id>/`.
Compare logical hashes and logical_quality_hash with native output. Container
OS/architecture/Python descriptors can change reproduction IDs; ID equality and
Parquet byte equality are not prerequisites for logical parity. Original saved
readiness blockers must remain the same.

## Explicit online mode

The default file has no credential definition, secret mount or online service.
Only load compose.online.yaml for separately authorized provider work. Supply an
explicit existing credential file outside the repository containing
`POLYGON_API_KEY=...`; it is mounted read-only at runtime under the mapped UID.
No key goes into an image, build argument or command argument. Compose profile
selection alone does not grant provider access: CLI `--online` is also required.

```sh
DRIFT_CREDENTIALS_FILE=/absolute/private/provider.env \
  docker compose --env-file configs/docker-work/.env \
  -f compose.yaml -f compose.online.yaml --profile online run --rm online \
  doctor --config /work/config.toml --online \
  --credentials-file /run/secrets/provider_credentials \
  --max-attempts 5 --deadline-seconds 120
```

This changes network mode to bridge while retaining non-root/read-only-root and
persistent mounts. No live provider command is part of D11 verification. The
online test uses a synthetic credential file and only checks readability and
read-only mounting, without making a provider request. The CLI's existing rate,
retry and subscription bounds still apply to any separately authorized run.

## Build and verification contracts

Dockerfile pins the official Python 3.15.2 slim-bookworm multi-platform index by
SHA256. docker/base.json records that index and its arm64/amd64 manifest digests.
The C++ runtime is explicitly pinned to Debian libstdc++6 12.2.0-14+deb12u1;
requirements.lock is installed with binary-only and hash requirements. Package
installation has index access disabled. There are no credential build arguments
or build secrets. Tests/source scaffolding are confined to a separate verification
target; production contains the installed package and default config.

.dockerignore denies all files unless explicitly allowed. Only approved package,
build and synthetic test inputs enter the context. Secret names, keys, data,
reports, logs, Git metadata, environments and QUSA remain excluded even inside an
otherwise allowed source directory. Runtime credentials are not part of a build.

Run complete Docker acceptance on a host matching the architecture:

```sh
python scripts/docker_verify.py --architecture arm64
# On a native amd64 host instead:
python scripts/docker_verify.py --architecture amd64
```

The verifier uses an isolated copy of tracked source, injects fake sentinel files
there, checks the actual BuildKit-filtered context, builds production and test
images, and runs the 37 D9/D10 integration tests with networking disabled. A
socket-guarded native synthetic XOM/XLE fixture is exported and replayed through
the actual offline Compose service. Ten logical table hashes and quality content
must match; read-only inputs stay unchanged and bind-mounted outputs survive
container removal. CLI success and integrity exits are checked, along with root,
config, replay and runtime-secret write restrictions. Saved image layers
(including gzip/zstd blobs), config/history and command logs are scanned for the
sentinels. No market data, actual credential or image is uploaded/pushed.

GitHub Actions runs actual arm64 first on ubuntu-24.04-arm, then amd64 on
ubuntu-24.04 only after arm64 passes. The existing full native offline/CodeQL jobs
remain separate. Docker version, Compose version, image/base identities,
architecture and assertion results appear as a D11_VERIFIED JSON record in each
job log. Unavailable runners/engines or failed checks remain pending; configuration
files alone do not establish container acceptance. Linux CI evidence does not
claim local Docker Desktop or full saved-market-data parity on the owner's Mac.
D12 performs the final foundation acceptance and keeps missing evidence explicit.

Primary references: [Compose profiles](https://docs.docker.com/compose/how-tos/profiles/),
[Docker build secret boundaries](https://docs.docker.com/build/building/secrets/),
[GitHub runner architectures](https://docs.github.com/en/actions/reference/runners/github-hosted-runners),
[Debian C++ runtime pin](https://packages.debian.org/bookworm/libstdc%2B%2B6).
