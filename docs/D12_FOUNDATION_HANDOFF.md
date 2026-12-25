# D12 foundation acceptance and handoff

D12 is an evidence packet, not permission to begin research. XOM/XLE in USD,
2024-12-09 through 2026-12-08, remain the approved daily-first scope. The existing
subscription's saved responses and preserved minute samples are the only inputs.
The owner installed and started Docker Desktop. The agent makes no new provider
requests, uploads no data and performs no runtime installation or model work.

## Acceptance state

`engineering_checks_passed=true`: fresh native replay, local Mac arm64 Docker
security/synthetic checks and full saved-market-data container parity pass.
`engineering_complete=false` until human engineering review/merge.
`real_data_accepted=false`: the saved acquisition-journal and historical-identity
blockers remain unresolved. The reviewed plan permits an engineering handoff with
blocked empirical capabilities; merging this packet does not accept the dataset.
A successful replay proves reproduction, not data readiness. Actual Docker
identities and local receipts are recorded in [D12 ACCEPTANCE REVIEW](https://github.com/ranasid17/openmarketkit/blob/060a99dce2455607cb09374a4274617a3b60ce22/docs/D12_ACCEPTANCE_REVIEW.md).

The native evidence schema is `version=1` from `scripts/foundation_verify.py`.
It includes selected dataset/audit/bundle IDs, active source/environment, all ten
logical table comparisons, counts/envelopes, source acquisition IDs and snapshot
bindings, original capability verdicts and finding rules, repeated HTML identity,
portable replay result, existing-file preservation count, network guard and the
two separate completion booleans. Its `pending` list describes checks outside that
native-only run, not a live inventory of the Docker checks established separately
below. The preserved pre-Docker native receipt remains unchanged. It is a local
JSON run receipt, not a new market
dataset, sealed acceptance artifact, or CI attestation. Its printed absolute paths
are local; never attach this receipt or its underlying data to public GitHub.

| Gate | State | Evidence / interpretation |
| --- | --- | --- |
| Provider access and identities | Pass for observed responses; continuity blocked | D2 endpoint evidence and D5 identity/alias provenance; D8 source evidence records actual query coverage. No claim of subscription access before the requested dates, or verified historical identity continuity. |
| Daily expected session spine | Pass | 501 prices per ticker; 501 retained pair sessions, 500 adjacent return pairs. Initial seeds are explicit; expected rows do not disappear at gaps. |
| Regular-session semantics | Pass for contracts; minute coverage partial | Frozen exchange calendar includes holidays, DST and early closes. Daily vendor OHLCV references are separate from minute boundary proxies. One preserved minute session per ticker does not establish full minute history or official auction/executable prices. |
| Raw provenance / action normalization | Pass for supported captured records | Ten-table raw-to-normalized reproduction verifies page hashes, source pointers, schemas and exact units. 17 actions: eight cash distributions per ticker and one XLE split; action-query coverage is not independent vendor-event assurance. |
| Return arithmetic / invalid transitions | Pass for implementation and observed rows | D6/D7 independent numerical tests cover split factors, cash per prior share, same-day ordering, adjacent-session gaps, invalid transitions and index restarts; 500 valid daily returns per ticker. |
| Native offline replay and portable relocation | Pass | D12 verifier repeats exact replay against the selected saved audit, replays the sealed bundle in a disposable separate workspace, and verifies existing files unchanged. All ten table hashes and quality content must match. |
| Audit → CSV → HTML | Pass | Existing audit readers verify JSON/CSV schemas and exact content. Report reloads verified tables/audit; D12 repeats HTML identity and preserves the saved verdict. D9 tests cover escaping, trace keys and deterministic report content. |
| Synthetic end-to-end / security / interruption | Pass when final-head checks pass | Full offline suite includes bounded transport, secret sanitization, hostile paths, raw/table/bundle corruption, interrupted atomic publication, independent arithmetic, audit gates and report/replay. D12 adds unrelated-bundle refusal, guarded network failure and preservation checks. |
| Linux arm64 and amd64 Docker | Pass for synthetic data on D11 | PR39 final-head [Docker run](https://github.com/ranasid17/drift-quant/actions/runs/48796141524); arm64 precedes amd64. Fresh D12 PR checks must also pass. This is not full-market-data container proof. |
| Local Mac Docker and actual saved-data container replay | Pass | Docker Desktop 4.102.0, Engine 29.10.1 and Compose 5.8.1, native arm64. Actual saved XOM/XLE replay matches all ten logical tables and quality content; HTML hashes match. Non-root/offline/read-only/persistence checks pass; 5,185 pre-existing evidence files and both bundle copies retain their hashes. |
| Acquisition journal disposition | Blocked | Two original legacy daily timestamp quarantines were revalidated in D5, but original acquisition journals remain incomplete. Issue #30 requires a versioned disposition; never rewrite original evidence or clear the gate merely because row counts match. |
| Historical identity / vendor assurance | Blocked / unknown | Historical identity continuity is unverified. Event completeness and delivery/finality remain explicit assurance limits. Do not silently assert these from a complete query or successful replay. |
| Data-only boundary / final acceptance | Pass scope; acceptance pending | No models, signals, portfolios, execution simulation, backtests or research splits. Human acceptance and outstanding checks are required before declaring the foundation accepted. |

## Native rerun

Use the existing Conda environment with locked dependencies. Installing the local
checkout below uses no package index or dependency resolution. Stop other Drift
writers first: this verification checks existing evidence bytes across the run,
while normal SQLite/catalog/lock bookkeeping remains mutable.

```sh
cd /Users/sidrana/Projects/drift
conda activate drift
PIP_NO_INDEX=1 python -m pip install --no-deps --no-build-isolation .
python scripts/check_dependency_inventory.py --installed
python -m pip check
python scripts/check_offline.py
python scripts/foundation_verify.py \
  --config configs/data_v1.toml \
  --dataset 2e54d3190717fd8c1f9b33bebf2bc45d61a2550c01c069005024e88f1a5dc34f \
  --audit c955cbc4ee1eee6610494431931be1e96d40c9720bbf4b54035c0f588291549f \
  --bundle configs/reports/exports/d10-3f945f875706cd9e
```

The verifier blocks HTTP socket connection/DNS and credential resolution in its
own process; there is no online mode. It emits one JSON object. Exit 0 means the
native evidence reconciles, including truthful blocked readiness; it is not release
acceptance. Exit 6 emits an allowlisted error and both booleans false for input,
integrity, config, replay or storage failure. Missing/corrupt inputs are never
redownloaded. Existing immutable replay/render records are reused only if identical;
new sidecars may be published. A failure may leave already-published valid sidecars;
it never rolls back or repairs original data. Portable temporary output is deleted
on exit; the source bundle stays local and unchanged.

## Repeat demonstrated Docker acceptance

Docker is installed and the checks below have passed locally. To repeat the
arm64 synthetic verifier:

```sh
python scripts/docker_verify.py --architecture arm64
```

It creates disposable synthetic workspaces; it builds locally but does not push
images. Image/dependency downloads need network during preparation. The replay
container itself has networking disabled. Then follow DOCKER_DELIVERY.md to create
a private host workspace, mount the existing D10 bundle read-only and replay into
a new writable output. The exact ordinary Compose sequence is:

```sh
python scripts/docker_prepare.py
# Copy the existing export into configs/docker-work/replay/bundle (private modes).
cp -R configs/reports/exports/d10-3f945f875706cd9e configs/docker-work/replay/bundle
docker compose --env-file configs/docker-work/.env build offline
docker compose --env-file configs/docker-work/.env run --rm offline \
  replay --bundle /work/replay/bundle --output /work/reports/d12-replay
```

Do not overwrite an existing bundle/workspace. If `d12-replay` already exists,
validate it with `reproduce` using its config or select a new destination. Verify
the production image architecture/non-root user, capture image ID and Docker/Compose
versions, compare all ten logical table hashes and logical quality hash to the
native receipt, and hash the read-only source bundle before/after. Record actual
commands, network isolation and persisted output; a successful container exit
alone is insufficient. Do not copy the full mutable data store into a read-only
mount and expect Store catalog initialization to work. No online credentials or
provider calls are needed for either verification.

## Contracts and continuation

See DRIFT_DATA_FOUNDATION_PLAN.md and D7_SCOPE_AMENDMENT.md for scope;
DAILY_RETURNS.md and ACTIONS.md for financial/session contracts;
QUALITY_AUDIT.md and HTML_REPORT.md for findings/rendering;
OFFLINE_REPRODUCTION.md for storage/revision failure behavior;
DOCKER_DELIVERY.md for mounts, ownership, secrets and architecture claims.
requirements.lock, schema/config/calendar/source fingerprints and manifests bind
reproduction. SQLite is a local catalog; immutable raw/Parquet/report files remain
the evidence. No database service or alternative provider is required.

Remaining work is bounded: obtain human engineering review/merge; resolve issue #30 via a
reviewed versioned journal disposition without mutation; decide how to evidence
historical identity continuity (or explicitly review a scope amendment); rerun
D8 and D12 against any new version, then obtain human acceptance. Do not change
readiness rules to manufacture a pass. Preserve prior artifacts and comparisons.
The project stops here until separately authorized beyond data foundation.
