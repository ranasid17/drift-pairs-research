# U02: local download service contract (proposed v1)

## Product summary

A single user opens Drift on their own computer, connects a Massive key for the current service session, chooses one supported ticker and date interval, previews the request, and starts a daily-bar download. Progress, waiting and errors remain visible. Finished results appear in a local library with a chart, table, coverage and Parquet export. Existing XOM/XLE pilot data remains separately identified.

Raw pages, checkpoints, Parquet and manifests stay in a private local workspace. The key is kept only in service memory until disconnect, inactivity expiry or shutdown. A browser refresh can reconnect to the same running service session; restarting the service clears the key and marks active jobs interrupted. Resuming requires the user to reconnect and explicitly resume. A failed or cancelled job never appears as a completed dataset. This contract targets one local user, not a shared or hosted service.

## Stack and boundary

Propose Python 3.15 standard-library HTTP server with a bounded worker thread and static local HTML/JS, using existing PyArrow for Parquet. This matches U01 and the pinned runtime without a new web or frontend dependency. The spike below proves only import/start/loopback routing, not production security, performance or Docker parity. U03 must implement and test those controls; a maintained third-party server remains an option if the controls prove unsuitable. Python 3.15.2 is required by the existing project; Docker uses a pinned Python 3.15.2 slim base. Browser and service use one origin; native service binds 127.0.0.1 and Docker publishes only 127.0.0.1 on the host.

Validate Host against the configured loopback host/port; reject untrusted Origin on all mutations. Issue a random per-process CSRF token through same-origin bootstrap and require it on every mutation alongside a random session cookie (`HttpOnly`, `SameSite=Strict`, scoped to local origin); no wildcard CORS, JSONP or state-changing GET. Refuse cross-site and DNS-rebinding attempts; restrict methods, content type and body size. Ensure error handling never echoes key, authenticated URL, traceback or private path. No CDN, analytics, dynamic destination, user path, or arbitrary query. Return `Cache-Control: no-store` for session/data APIs. Local service is not a security boundary against other processes running as the same user.

## Session and secrets

`POST /api/v1/session/connect` receives `{ "api_key": "<secret>" }` in a JSON body over loopback only. A bounded harmless provider check returns `{ "connected": true, "access": "limited_check" }`; this does not prove historical entitlements. TLS-verified transport sends credential to an allowlisted Massive host in an authorization header and never forwards it across redirects. Secret never appears in responses, URLs, logs, storage, manifests, crash reports, browser local/session storage or subprocess arguments. Browser clears the field immediately. A session identifier authenticates UI session, and is separate from the in-memory credential. One session/workspace, explicit idle expiry 30 minutes; do not log identifiers. `POST /api/v1/session/disconnect` requests cancellation if needed, clears the credential after any in-flight request exits, and returns `{"state":"disconnecting"}` or `{"state":"disconnected"}`. Server shutdown clears process memory; no promise of cryptographic zeroization.

## API shape and UI mapping

All routes below are proposed, under `/api/v1`. Errors use `{ "error": { "code": "ACCESS_DENIED", "message": "Access denied. Check your subscription.", "retryable": false } }`. Messages are allowlisted; provider body is not returned. Examples are illustrative contracts, not implemented endpoints.

| UI state/action | Request | Example success / outcome |
|---|---|---|
| Connect; denied | `POST /session/connect` | `200 {"connected":true,"access":"limited_check"}`; `401 CREDENTIAL_REJECTED`, `403 ACCESS_DENIED` or `503 PROVIDER_UNAVAILABLE` |
| Resolve ticker | `POST /instruments/resolve {"ticker":"AAPL"}` | `200 {"ticker":"AAPL","name":"Example","type":"common_stock","currency":"USD"}`; `404 TICKER_NOT_FOUND`, `422 UNSUPPORTED_INSTRUMENT` |
| Review request | `POST /downloads/preview {"ticker":"AAPL","start":"2025-01-02","end":"2025-01-31"}` | `200 {"ticker":"AAPL","start":"2025-01-02","end":"2025-01-31","frequency":"day","adjusted":false,"estimated_requests":3}`. Count is an estimate, not a quota promise. This route performs only documented reference access; no bulk acquisition. |
| Start | `POST /jobs` with frozen preview ID and idempotency key | `202 {"job_id":"<opaque-id>","state":"queued"}`; exact retry returns same job; different request while busy returns `409 JOB_BUSY`. |
| Progress/rate limit | `GET /jobs/{id}` | `200 {"state":"waiting_for_rate_limit","completed_partitions":1,"total_partitions":3,"retry_after_seconds":12}`. Pages are not invented percentages. |
| Cancel/resume | `POST /jobs/{id}/cancel`; `POST /jobs/{id}/resume` | `202 {"state":"cancel_requested"}`; resume `202 {"state":"queued"}` only after reconnect and verified checkpoint. Invalid state `409 INVALID_JOB_STATE`; corrupt checkpoint `409 CHECKPOINT_INVALID`. |
| Empty/saved library | `GET /datasets?limit=50&cursor=<opaque>` | `200 {"items":[],"next_cursor":null}`; items include ID, ticker, interval, count, coverage and artifact kind. |
| Chart/table | `GET /datasets/{id}/bars?limit=100&cursor=<opaque>` | `200 {"items":[{"date":"2025-01-02","open":"100.1200","high":"102","low":"99","close":"101","volume":"1200"}],"next_cursor":null}`. Numeric strings preserve decimal meaning. Hard cap 500 rows/page. |
| Export | `GET /datasets/{id}/parquet` | `200 application/vnd.apache.parquet` attachment; unknown ID `404 DATASET_NOT_FOUND`; integrity failure `409 ARTIFACT_INVALID`. |

Reject invalid dates, ranges exceeding five calendar years, unsupported symbols, invalid preview IDs and invalid IDs with safe 400/422 errors. An empty completed provider query produces zero rows and an explicit `empty` coverage outcome, not an entitlement diagnosis. Incomplete pagination yields a failed or interrupted job and never a completed artifact. A 403 alone is `ACCESS_DENIED`, not a claim of the precise cause. 429 respects Retry-After and bounded deadline; timeouts and 5xx retry with existing conservative budget. Shared root-level rate ledger and writer lock prevent U01/U03 UI work and legacy CLI from accidentally exceeding limits or publishing concurrently. Tests must establish actual interaction before claiming this integration.

## Jobs and data

States: queued → running ↔ waiting_for_rate_limit → completed/failed; queued/running/waiting → cancel_requested → cancelled at a safe page boundary; process termination → interrupted; explicit resume after integrity and compatibility checks → queued. Terminal states are immutable; a deliberate new download creates a fresh attempt. A workspace has one active job; idempotency binds token to canonical request and rejects reuse with different input. The frozen preview binds ticker, dates, frequency, convention, allowed provider, schema and relevant contract versions; revalidate its age and identity at submit. Job metadata, sanitized page evidence, partition counts and checkpoints persist atomically. Credentials do not. No automatic network activity after restart.

Store in a separate private `downloads/v1/` namespace with staging, immutable per-attempt raw evidence, manifests and published datasets, catalog-last registration, locks and crash recovery. Dataset ID derives from canonical inputs and content hashes, not timestamps/paths/output IDs; verify before reading. Preview/export take opaque validated IDs only and enforce containment; reject symlinks and traversal. Reuse vetted storage and transport components without altering their existing contracts; if impossible, propose a versioned adapter rather than weaken v1.

Proposed Parquet schema: `ticker` UTF-8; `session_date` date32; `provider_timestamp_ms` int64; `open/high/low/close/volume` nullable decimal128(28,12), with explicit reject/quarantine rules for unrepresentable inputs; `source_ref` links sanitized page and row. Preserve exact JSON number lexemes in raw evidence before conversion. Use the repository's versioned daily timestamp/session contract (including December 7, 2026 change), not UTC date truncation. Request `adjusted=false`; bars are vendor daily qualifying-trade measurements, not official auction prices or fills. No fabricated bars or forward fill. Manifest records version, instrument evidence, source contracts, requested and observed bounds, retrieval time, row count, distinct missing expected sessions, pagination completeness, content hashes, calendar, and coverage limitations. A missing bar can mean no qualifying trades. Display partial coverage separately from job completion.

The accepted XOM/XLE pilot has its own dataset, audit and human acceptance receipt. New daily downloads are `vendor_daily_download_v1`, not accepted research datasets: no corporate actions, total returns or pair-readiness claim. The existing preview may read the pilot separately under its original metadata; it must not relabel that pilot as a new download.

## Compatibility and regression boundary

`acquisition.plan.source_fingerprint()` hashes every `.py`/`.json` under installed `drift_data`, plus versions of exchange-calendars, numpy, pandas, tzdata and jsonschema. `check_plan(..., require_current=True)` rejects a different current fingerprint; adding modules or changing one of those dependencies can block old acquisition plans. `reproduction.run.source_files()` also hashes the installed package tree; its environment records source hash, dependencies and runtime. Reproduction reports source match and portable bundle verification compares bundled and active source to stored hashes (`bundle.py`). Therefore put UI/server modules outside `src/drift_data` where possible, preserve its locked dependencies, and do not silently modify manifests or suppress comparisons. Changes to shared provider/storage code can still change fingerprints; test and provide a versioned, explicit compatibility/replay strategy before implementing them. A separate UI directory alone does not prove old artifacts replay on every future runtime.

Review `tests/test_reproduction.py` for portable relocation, exact logical/quality results, source mismatch, extra/missing/tampered bundle files and fail-closed handling; also retain acquisition plan, transport, storage interruption and existing Docker/offline guard checks when those components change. U02 has not rerun those suites or proven old artifacts with a new service.

## Isolated compatibility spike

On macOS 15.7.3 arm64, Python 3.15.2, stdlib only, an isolated venv imported `http.server`, `threading` and `urllib.request`; a server bound to 127.0.0.1 on an ephemeral port and returned `200` / `ok`. No provider requests or credentials. No dependency was added or resolved; the venv used the Python distribution's bundled standard library. Reproduce:

```sh
/Users/sidrana/miniforge3/envs/drift/bin/python -m venv /private/tmp/drift-u02-spike
/private/tmp/drift-u02-spike/bin/python -m http.server 8766 --bind 127.0.0.1 --directory /private/tmp
# In another terminal: curl -I http://127.0.0.1:8766/
# Stop the server with Ctrl-C.
```

The actual automated smoke used an ephemeral port and a handler returning `ok`, not the directory-serving command above. It did not install the full locked dependency set or test Docker. U03 must verify the integrated stack, applicable locked dependencies and container architecture before claiming delivery.

## Sid's review

1. Is one local user, one ticker/request and raw unadjusted daily data the right first delivery?
2. Is session-only key entry with a 30-minute idle expiry acceptable?
3. Are interruption, explicit reconnection and resume understandable?
4. Are coverage gaps and the distinction from the accepted pilot clear?
5. Is the proposed one-service experience adequate before production service work begins?

No further decision is required to finish this design draft. Expiry duration is a product recommendation for Sid to adjust; actual provider entitlement and production security remain implementation and verification tasks.
